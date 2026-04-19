"""Shared tool definitions for Ollama and Gemini LLM clients."""

# OpenAI-compatible format (used by Ollama directly)
TOOL_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "play_music",
            "description": "로컬 음악 폴더에서 곡을 검색해 재생한다.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "곡/가수 검색어. 비우면 랜덤",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stop_music",
            "description": "재생 중인 음악을 멈춘다.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_time",
            "description": "현재 시각을 알려준다.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_app",
            "description": "윈도우에서 앱을 실행한다. spotify, discord, chrome, vscode, obsidian, steam, calc 등.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "앱 이름 (예: spotify, discord)",
                    }
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "close_app",
            "description": "윈도우에서 실행 중인 앱을 종료한다.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "앱 이름"}
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_shell",
            "description": "임의의 PowerShell 명령을 실행한다. 위험하므로 명확한 요청에만 사용.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "PowerShell 명령",
                    }
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_volume",
            "description": "시스템 볼륨을 조절한다. up/down/mute 또는 0~100 수치.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "description": "up, down, mute, 또는 0~100 숫자",
                    }
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "웹 브라우저에서 검색을 연다.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "검색할 내용",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "type_text",
            "description": "현재 포커스된 앱에 텍스트를 타이핑한다.",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "타이핑할 텍스트",
                    }
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "press_key",
            "description": "키보드 단축키를 누른다. 예: ctrl+c, alt+tab, enter, escape.",
            "parameters": {
                "type": "object",
                "properties": {
                    "keys": {
                        "type": "string",
                        "description": "키 조합 (예: ctrl+c, alt+f4, win+d)",
                    }
                },
                "required": ["keys"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_clipboard",
            "description": "클립보드에 복사된 텍스트를 읽는다.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_clipboard",
            "description": "텍스트를 클립보드에 복사한다.",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "클립보드에 복사할 텍스트",
                    }
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_timer",
            "description": "N초 후에 알림을 준다. 타이머/알람 용도.",
            "parameters": {
                "type": "object",
                "properties": {
                    "seconds": {
                        "type": "integer",
                        "description": "몇 초 후 알림 (예: 300 = 5분)",
                    },
                    "message": {
                        "type": "string",
                        "description": "알림 메시지 (예: 라면 다 됐어!)",
                    },
                },
                "required": ["seconds"],
            },
        },
    },
]


def to_gemini_tools() -> list[dict]:
    """Convert OpenAI tool schema to Gemini functionDeclarations format."""
    declarations = []
    for tool in TOOL_SCHEMA:
        fn = tool["function"]
        decl = {"name": fn["name"], "description": fn["description"]}
        params = fn.get("parameters", {})
        if params.get("properties"):
            decl["parameters"] = params
        declarations.append(decl)
    return [{"functionDeclarations": declarations}]


def to_claude_tools() -> list[dict]:
    """Convert OpenAI tool schema to Anthropic tool format."""
    tools = []
    for tool in TOOL_SCHEMA:
        fn = tool["function"]
        tools.append({
            "name": fn["name"],
            "description": fn["description"],
            "input_schema": fn.get("parameters", {"type": "object", "properties": {}}),
        })
    return tools
