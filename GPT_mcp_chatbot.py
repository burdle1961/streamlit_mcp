import os
from dotenv import load_dotenv

# .env 파일에서 환경 변수를 로드합니다.
load_dotenv()

import asyncio
import json
import streamlit as st
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openai import OpenAI

# 페이지 설정
st.set_page_config(
    page_title="MCP OpenAI Chatbot",
    page_icon="🤖",
    layout="centered"
)

API_KEY = os.environ.get("OPENAI_API_KEY")
if not API_KEY:
    st.error("OPENAI_API_KEY 환경 변수가 설정되지 않았습니다. .env 파일을 확인해주세요.")
    st.stop()

# OpenAI 클라이언트 초기화
client = OpenAI(base_url="https://factchat-cloud.mindlogic.ai/v1/gateway", api_key=API_KEY)


async def get_mcp_tools_and_session(server_params):
    """MCP 서버와 연결하여 도구 목록을 가져오기 위한 비동기 함수"""
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as mcp_client:
            await mcp_client.initialize()
            response = await mcp_client.list_tools()
            
            tools = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.input_schema
                    }
                }
                for t in response.tools
            ]
            return tools, mcp_client


async def process_chat_with_mcp(prompt, tools, server_params):
    """사용자 메시지를 받아 OpenAI를 호출하고, 필요시 MCP 도구를 실행한 뒤 최종 응답을 반환합니다."""
    messages = [
        {"role": "user", "content": prompt}
    ]
    
    # 1단계: OpenAI 호출 (도구 포함)
    chat_completion = client.chat.completions.create(
        model="gpt-5.5",
        messages=messages,
        tools=tools if tools else None
    )
    
    response_message = chat_completion.choices[0].message
    tool_calls = response_message.tool_calls
    
    if tool_calls:
        # MCP 서버와 다시 세션을 맺고 도구 실행 (Stdio 방식은 요청마다 프로세스가 관리되므로 세션 유지 필요)
        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as mcp_client:
                await mcp_client.initialize()
                
                tool_call = tool_calls[0]
                tool_name = tool_call.function.name
                args = json.loads(tool_call.function.arguments)
                
                # 도구 실행
                tool_response = await mcp_client.call_tool(tool_name, args)
                
                # 최종 응답 메시지 구성
                final_messages = messages + [
                    response_message,
                    {
                        "role": "tool",
                        "content": json.dumps(tool_response.model_dump()),
                        "tool_call_id": tool_call.id
                    }
                ]
                
                final_completion = client.chat.completions.create(
                    model="gpt-5.5",
                    messages=final_messages,
                    tools=tools
                )
                return final_completion.choices[0].message.content
    else:
        return response_message.content


# --- Streamlit UI 구현 ---
st.title("🤖 MCP 기반 OpenAI 챗봇")
st.write("MCP 서버(`gemini_mcp_server.py`)와 연동된 OpenAI 모델과 대화하세요.")

# 서버 파라미터 정의
# server_params = StdioServerParameters(
#     command="python",
#     args=["./gemini_mcp_server.py"]
# )

from pathlib import Path
import sys

server_script = Path(__file__).resolve().parent / "gemini_mcp_server.py"

# --- 사이드바: API 서버 URL 입력 ---
with st.sidebar:
    st.header("🔗 REST API 서버")
    api_url_input = st.text_input(
        "API 서버 URL",
        value=st.session_state.get("api_url", "http://localhost:8000"),
        key="api_url_input",
    )
    apply_clicked = st.button("적용 / 재연결")

# 최초 실행이거나 [적용] 버튼을 누르면 URL을 확정하고 도구 목록을 다시 로드
if "api_url" not in st.session_state or apply_clicked:
    st.session_state.api_url = api_url_input.strip().rstrip("/")
    st.session_state.pop("tools", None)  # 도구 목록 재로드 유도

api_url = st.session_state.api_url

server_params = StdioServerParameters(
    command=sys.executable,
    args=[str(server_script), api_url],
    env={**os.environ},
)

# 도구 목록 로드 (URL 적용 시 다시 실행됨)
if "tools" not in st.session_state:
    with st.spinner("MCP 서버에 연결하여 도구 목록을 불러오는 중..."):
        try:
            tools, _ = asyncio.run(get_mcp_tools_and_session(server_params))
            st.session_state.tools = tools
            st.session_state.server_connected = True
            st.session_state.pop("connection_error", None)
        except Exception as e:
            st.session_state.tools = []
            st.session_state.server_connected = False
            st.session_state.connection_error = str(e)

# 사이드바에 상태 표시
with st.sidebar:
    st.header("⚙️ 시스템 상태")
    st.caption(f"현재 API URL: {api_url}")
    if st.session_state.get("server_connected", False):
        st.success("MCP 서버 연결 성공")
        st.write(f"**로드된 도구 개수:** {len(st.session_state.tools)}개")
        with st.expander("도구 목록 보기"):
            for t in st.session_state.tools:
                st.code(f"- {t['function']['name']}: {t['function']['description']}")
    else:
        st.error("MCP 서버 연결 실패")
        if "connection_error" in st.session_state:
            st.warning(st.session_state.connection_error)


# 대화 기록 초기화
if "messages" not in st.session_state:
    st.session_state.messages = []

# 기존 대화 기록 출력
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

# 사용자 입력 처리
if prompt := st.chat_input("메시지를 입력하세요..."):
    if not st.session_state.get("server_connected", False):
        st.error("MCP 서버와 연결되지 않아 대화를 진행할 수 없습니다. 설정을 확인해주세요.")
        st.stop()

    # 사용자 메시지 추가 및 출력
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    # 어시스턴트 응답 생성
    with st.chat_message("assistant"):
        with st.spinner("생각 중... (MCP 도구 실행 포함)"):
            try:
                # 비동기 로직 실행
                response_content = asyncio.run(
                    process_chat_with_mcp(prompt, st.session_state.tools, server_params)
                )
                st.markdown(response_content)
                # 대화 기록에 저장
                st.session_state.messages.append({"role": "assistant", "content": response_content})
            except Exception as e:
                error_msg = f"오류가 발생했습니다: {e}"
                st.error(error_msg)
                st.session_state.messages.append({"role": "assistant", "content": error_msg})