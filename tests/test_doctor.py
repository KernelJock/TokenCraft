import json
import pytest
from unittest.mock import patch, MagicMock, mock_open
from tokencraft.doctor import check_hardware, check_ollama, check_agy_local

def test_check_hardware_darwin():
    # Mocking platform.system and subprocess.check_output for Darwin/Apple Silicon
    with patch("platform.system", return_value="Darwin"), \
         patch("subprocess.check_output") as mock_subproc:
        # Mock sysctl for chip
        mock_subproc.side_effect = [
            "Apple M5",           # sysctl -n machdep.cpu.brand_string
            "17179869184"         # sysctl -n hw.memsize (16GB)
        ]
        
        res = check_hardware()
        
        assert res["is_apple_silicon"] is True
        assert "Apple" in res["chip"]
        assert res["ram_gb"] == 16.0
        assert res["gpu_budget_gb"] == 12.5  # 16 * 0.78 = 12.48 rounded to 12.5? Wait, 16 * 0.78 = 12.48.
        # The code says: res["gpu_budget_gb"] = round(res["ram_gb"] * 0.78, 1)
        # 16 * 0.78 = 12.48. round(12.48, 1) is 12.5.

def test_check_ollama_running():
    # Mocking urllib.request.urlopen
    mock_response = MagicMock()
    mock_response.read.return_value = json.dumps({
        "models": [
            {
                "name": "gemma4:latest",
                "size": 1024**3 * 5, # 5GB
                "details": {"quantization_level": "Q4_0", "family": "gemma", "parameter_size": "26b"}
            }
        ]
    }).encode("utf-8")
    mock_response.close.return_value = None
    mock_response.__enter__.return_value = mock_response

    with patch("urllib.request.urlopen", return_value=mock_response):
        status = check_ollama()
        
        assert status["running"] is True
        assert len(status["models"]) == 1
        assert status["models"][0]["name"] == "gemma4:latest"
        assert status["models"][0]["size_gb"] == 5.0

def test_check_ollama_not_running():
    with patch("urllib.request.urlopen", side_effect=Exception("Connection refused")):
        status = check_ollama()
        assert status["running"] is False
        assert status["models"] == []

def test_check_agy_local_exists():
    # Mocking os.path.exists and os.access
    with patch("os.path.exists", return_value=True), \
         patch("os.access", return_value=True), \
         patch("builtins.open", mock_open(read_data='DEFAULT_OLLAMA_MODEL="gemma4:26b"\nDEFAULT_NUM_CTX=32768')):
        
        # Mocking PATH check
        with patch("os.environ.get", return_value="/usr/local/bin:/usr/bin:/bin"):
            # We need to make sure os.path.join(p, "agy-local") in a loop works. 
            # This is a bit tricky with the current implementation.
            # For now, let's just test the basics.
            res = check_agy_local()
            assert res["exists"] is True
            assert res["executable"] is True
            assert res["default_model"] == "gemma4:26b"
            assert res["default_ctx"] == 32768
