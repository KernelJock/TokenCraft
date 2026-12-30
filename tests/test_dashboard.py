import os
import pytest
from unittest.mock import patch, MagicMock
from tokencraft.dashboard import generate_dashboard_html

@pytest.fixture
def mock_system_info():
    with patch("tokencraft.dashboard.check_hardware") as mock_hw, \
         patch("tokencraft.dashboard.check_agy_local") as mock_agy:
        
        mock_hw.return_value = {
            "chip": "Apple M3 Max",
            "ram_gb": 64.0,
            "gpu_budget_gb": 48.0
        }
        mock_agy.return_value = {
            "default_model": "gemma4:26b-a4b-it-qat",
            "default_ctx": 32768
        }
        yield mock_hw, mock_agy

def test_generate_dashboard_html_with_data(tmp_path, mock_system_info):
    # Prepare mock data
    data = {
        "session_id": "test-session",
        "cache_hit_rate": 50.0,
        "input_tokens": 1000,
        "cache_read_tokens": 500,
        "output_tokens": 500,
        "billed_tokens": 1500,
        "total_turns": 5,
        "local": {"runs": 2, "total_tokens": 2000},
        "offload_ratio": 30.0
    }
    
    # Use tmp_path for the output file
    out_path = str(tmp_path / "test_dash.html")
    
    html = generate_dashboard_html(data=data, output_path=out_path)
    
    assert html is not None
    assert os.path.exists(out_path)
    
    with open(out_path, "r", encoding="utf-8") as f:
        content = f.read()
        assert "TokenCraft Cockpit" in content
        assert "test-session" in content
        assert "50%" in content # cache rate
        assert "2,000" in content # local tokens
        assert "5" in content # total turns

def test_generate_dashboard_html_minimal_data(tmp_path, mock_system_info):
    # Test with minimal data to ensure defaults are used
    data = {
        "session_id": "min-session"
    }
    
    out_path = str(tmp_path / "min_dash.html")
    html = generate_dashboard_html(data=data, output_path=out_path)
    
    assert html is not None
    with open(out_path, "r", encoding="utf-8") as f:
        content = f.read()
        assert "min-session" in content
        # Check that default values (0%) are handled
        assert "0%" in content
        
def test_generate_dashboard_html_no_data(tmp_path, mock_system_info):
    # Test when no data is provided (should trigger find_transcript/parse_transcript)
    # We'll mock those to avoid real file system/transcription logic
    with patch("tokencraft.dashboard.find_transcript", return_value="/fake/path.jsonl"), \
         patch("tokencraft.dashboard.parse_transcript", return_value=None), \
         patch("os.path.exists", return_value=False):
        
        out_path = str(tmp_path / "empty_dash.html")
        html = generate_dashboard_html(data=None, output_path=out_path)
        
        # If parse_transcript returns None, it should use default empty data
        assert "TokenCraft Cockpit" in html
        assert "0%" in html