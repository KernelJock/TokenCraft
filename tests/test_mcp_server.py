import json
from unittest.mock import patch, MagicMock
from tokenwhack.mcp_server import handle_request, APP_URI

def test_handle_request_initialize():
    req = {"method": "initialize", "id": "1"}
    res = handle_request(req)
    assert res["jsonrpc"] == "2.0"
    assert res["result"]["serverInfo"]["name"] == "tokenwhack-mcp"

def test_handle_request_tools_list():
    req = {"method": "tools/list", "id": "2"}
    res = handle_request(req)
    assert res["jsonrpc"] == "2.0"
    assert res["result"]["tools"][0]["name"] == "tokenwhack_doctor"

def test_handle_request_resources_list():
    req = {"method": "resources/list", "id": "3"}
    res = handle_request(req)
    assert res["jsonrpc"] == "2.0"
    assert res["result"]["resources"][0]["uri"] == APP_URI

@patch("tokenwhack.mcp_server.find_transcript")
@patch("tokenwhack.mcp_server.parse_transcript")
@patch("tokenwhack.mcp_server.generate_dashboard_html")
def test_handle_request_render_dashboard(mock_gen_html, mock_parse, mock_find):
    mock_find.return_value = "/path/to/transcript.jsonl"
    mock_parse.return_value = {"session_id": "test-session"}
    mock_gen_html.return_value = "<html>TokenWhack Cockpit</html>"

    req = {
        "method": "tools/call",
        "id": "4",
        "params": {
            "name": "tokenwhack_render_dashboard",
            "arguments": {"session_id": "test-session"}
        }
    }
    res = handle_request(req)

    assert mock_gen_html.called
    text = res["result"]["content"][0]["text"]
    assert "tokenwhack_dashboard.html" in text
    assert '<agent-embed src="file://' in text
    assert res["result"]["structuredContent"] == {"session_id": "test-session"}
