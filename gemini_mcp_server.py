#!/usr/bin/env python3

import json
import sys
from typing import Any, Dict

import httpx
from httpx import ConnectError
from mcp.server import MCPServer

mcp = MCPServer("MCP-demo-server")
EXTERNAL_API_URL = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://localhost:8000"


def _log(message: str) -> None:
    """stdio 통신(stdout)과 섞이지 않도록 stderr로 로그를 출력합니다."""
    print(message, file=sys.stderr, flush=True)


async def _get_json(path: str, timeout: float = 10.0) -> Dict[str, Any]:
    """외부 REST API GET 요청을 처리하고 JSON 응답을 반환합니다."""
    url = f"{EXTERNAL_API_URL}{path}"
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(url, timeout=timeout)
            response.raise_for_status()
            return {"success": True, "data": response.json()}
    except httpx.HTTPStatusError as e:
        status = e.response.status_code
        error_message = "제품을 찾을 수 없습니다" if status == 404 else f"API 호출 실패: {status}"
        return {"success": False, "error": error_message}
    except httpx.RequestError as e:
        return {"success": False, "error": f"네트워크 오류 또는 API 호출 실패: {str(e)}"}
    except Exception as e:
        return {"success": False, "error": f"알 수 없는 오류: {str(e)}"}


def _to_json_str(payload: Dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


@mcp.tool()
async def get_product_list() -> str:
    """모든 제품 목록 조회"""
    res = await _get_json("/api/products")
    if not res["success"]:
        return _to_json_str(res)

    product_list = res["data"]
    total_count = len(product_list) if isinstance(product_list, list) else 0
    return _to_json_str(
        {
            "success": True,
            "products": product_list,
            "total_count": total_count,
        }
    )


@mcp.tool()
async def get_product_info(product_id: str) -> str:
    """제품 ID로 제품 정보 조회

    Args:
        product_id: 조회할 제품의 ID
    """
    res = await _get_json(f"/api/products/{product_id}")
    if not res["success"]:
        return _to_json_str(res)

    return _to_json_str(
        {
            "success": True,
            "product_info": res["data"],
        }
    )


@mcp.tool()
async def check_inventory(product_id: str) -> str:
    """제품 재고 확인

    Args:
        product_id: 재고를 확인할 제품의 ID
    """
    res = await _get_json(f"/api/inventory/{product_id}")
    if not res["success"]:
        return _to_json_str(res)

    return _to_json_str(
        {
            "success": True,
            "inventory_info": res["data"],
        }
    )


@mcp.tool()
async def get_current_price(product_id: str) -> str:
    """제품의 현재 가격 조회

    Args:
        product_id: 가격을 조회할 제품의 ID
    """
    res = await _get_json(f"/api/pricing/{product_id}")
    if not res["success"]:
        return _to_json_str(res)

    return _to_json_str(
        {
            "success": True,
            "price_info": res["data"],
        }
    )


@mcp.tool()
async def search_products(keyword: str) -> str:
    """제품명으로 제품 검색

    Args:
        keyword: 검색할 키워드
    """
    normalized_keyword = keyword.lower()
    res = await _get_json(f"/api/products/search/{normalized_keyword}")
    if not res["success"]:
        return _to_json_str(res)

    search_results = res["data"]
    if isinstance(search_results, dict):
        total_count = search_results.get(
            "total_count",
            len(search_results.get("items", search_results.get("results", []))),
        )
    elif isinstance(search_results, list):
        total_count = len(search_results)
    else:
        total_count = 0

    return _to_json_str(
        {
            "success": True,
            "keyword": normalized_keyword,
            "results": search_results,
            "total_count": total_count,
        }
    )


async def check_api_status() -> None:
    """외부 API 서버의 동작 여부를 확인합니다."""
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(EXTERNAL_API_URL, timeout=5.0)
            response.raise_for_status()
            _log(">> 외부 API 서버가 정상적으로 응답합니다.")
    except (ConnectError, httpx.TimeoutException):
        raise RuntimeError(
            f"오류: 외부 API 서버({EXTERNAL_API_URL})가 실행 중이거나 접근 가능한지 확인해주세요."
        )
    except Exception as e:
        _log(f">> 외부 API 서버 상태 확인 중 오류 발생: {e}")
        raise


if __name__ == "__main__":
    import asyncio

    try:
        asyncio.run(check_api_status())
        mcp.run(transport="stdio")
    except RuntimeError as e:
        _log(str(e))
        sys.exit(1)
    except Exception as e:
        _log(f"서버 실행 중 알 수 없는 오류 발생: {e}")
        sys.exit(1)