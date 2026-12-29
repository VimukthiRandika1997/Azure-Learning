"""Code execution tool inside the sandbox."""

import os
import subprocess
from typing import Dict, Any


def execute_shell(command: str, timeout: int = 30) -> Dict[str, Any]:
    """Execute a bash command in the /workspace directory."""
    workdir = "/workspace" if os.path.exists("/workspace") else os.getcwd()
    try:
        proc = subprocess.run(
            ["/bin/bash", "-c", command],
            cwd=workdir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
        )
        return {
            "exit_code": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
            "success": proc.returncode == 0,
        }
    except subprocess.TimeoutExpired:
        return {
            "exit_code": -1,
            "stdout": "",
            "stderr": f"Command timed out after {timeout} seconds",
            "success": False,
        }
    except Exception as ex:
        return {
            "exit_code": -1,
            "stdout": "",
            "stderr": str(ex),
            "success": False,
        }


def execute_python_script(script_code: str, filename: str = "temp_script.py", timeout: int = 30) -> Dict[str, Any]:
    """Write and execute a Python script in /workspace."""
    workdir = "/workspace" if os.path.exists("/workspace") else os.getcwd()
    file_path = os.path.join(workdir, filename)
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(script_code)

    return execute_shell(f"python {filename}", timeout=timeout)
