import time
import random
import subprocess
from datetime import datetime

# Import the actual TelemetryDB to ensure we use the correct schema and WAL mode
import sys
import os

# Add project root to sys.path to allow importing tokenwhack
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from tokenwhack.db import TelemetryDB

def simulate_usage(duration_seconds=60, interval=5):
    """
    Simulates a stream of telemetry events:
    - Local (Ollama) usage
    - Cloud (API) usage
    """
    db = TelemetryDB()
    print(f"🚀 Starting telemetry simulation for {duration_seconds} seconds...")
    print(f"📝 Writing to: {db.db_path}")
    print("Press Ctrl+C to stop.\n")

    start_time = time.time()
    
    try:
        while time.time() - start_time < duration_seconds:
            # 1. Simulate a Local Session (Ollama)
            local_prompt = random.randint(10, 100)
            local_comp = random.randint(20, 200)
            print(f"[{datetime.now().strftime('%H:%M:%S')}] 🏠 Local Event: {local_prompt} in, {local_comp} out")
            db.log_event(
                source="local",
                event_type="token_usage",
                model_name="llama3",
                prompt_tokens=local_prompt,
                completion_tokens=local_comp,
                vram_gb=4.2
            )

            time.sleep(random.uniform(1, 3))

            # 2. Simulate a Cloud Session (Antigravity/Gemini)
            cloud_prompt = random.randint(500, 1000)
            cloud_comp = random.randint(200, 500)
            print(f"[{datetime.now().strftime('%H:%M:%S')}] ☁️ Cloud Event: {cloud_prompt} in, {cloud_comp} out")
            db.log_event(
                source="cloud",
                event_type="token_usage",
                model_name="gemini-pro",
                prompt_tokens=cloud_prompt,
                completion_tokens=cloud_comp
            )

            # 3. Simulate a System Metric (macOS)
            cpu = random.uniform(5.0, 15.0)
            print(f"[{datetime.now().strftime('%H:%M:%S')}] ⚙️ System Metric: CPU {cpu:.1f}%")
            db.log_event(
                source="system",
                event_type="system_stat",
                cpu_usage=cpu
            )

            time.sleep(interval)

    except KeyboardInterrupt:
        print("\n🛑 Simulation stopped by user.")

if __name__ == "__main__":
    simulate_usage()
