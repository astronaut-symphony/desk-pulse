import ctypes
import json
import os
import re
import subprocess
import time
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime
from pathlib import Path

try:
    import serial
except ImportError:
    print("Required library 'pyserial' is not installed.")
    try:
        choice = input("Install it now? [Y/n]: ").strip().lower()
    except EOFError:
        choice = "n"
    if choice in {"y", "yes", ""}:
        import subprocess as _sp, sys as _sys
        result = _sp.run([_sys.executable, "-m", "pip", "install", "pyserial"], check=False)
        if result.returncode != 0:
            print("Failed to install pyserial. Run manually: pip install pyserial")
            raise SystemExit(1)
        print("pyserial installed. Please run the script again.")
        raise SystemExit(0)
    else:
        print("pyserial is required to run this script.")
        raise SystemExit(1)

LHM_URL = "http://localhost:8085/data.json"
LHM_RELEASE_API = "https://api.github.com/repos/LibreHardwareMonitor/LibreHardwareMonitor/releases/latest"
ROOT_DIR = Path(__file__).resolve().parent
LIB_DIR = ROOT_DIR / "lib"
MANAGED_LHM_DIR = LIB_DIR / "LibreHardwareMonitor"
LHM_EXE_NAME = "LibreHardwareMonitor.exe"
CONFIG_FILE = ROOT_DIR / "config.json"
COM_PORT = "COM5"
BAUD_RATE = 115200


def load_config():
    if CONFIG_FILE.exists():
        try:
            with CONFIG_FILE.open() as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_config(data):
    existing = load_config()
    existing.update(data)
    with CONFIG_FILE.open("w") as f:
        json.dump(existing, f, indent=2)


def parse_val(raw):
    """Convert strings like '17,2 %' or '0,3 KB/s' to float."""
    try:
        return float(str(raw).split()[0].replace(",", "."))
    except Exception:
        return 0.0


def find_in_group(node, group, sensor):
    """Find sensor value inside a named group anywhere in the tree."""
    if node.get("Text") == group:
        for child in node.get("Children", []):
            if child.get("Text") == sensor:
                return child.get("Value", "N/A")
    for child in node.get("Children", []):
        result = find_in_group(child, group, sensor)
        if result is not None:
            return result
    return None


def find_under(node, parent, group, sensor):
    """Find a sensor inside a group, limited to a specific parent node."""
    if node.get("Text") == parent:
        return find_in_group(node, group, sensor)
    for child in node.get("Children", []):
        result = find_under(child, parent, group, sensor)
        if result is not None:
            return result
    return None


def fmt(val, decimals=1):
    try:
        return f"{parse_val(val):.{decimals}f}"
    except Exception:
        return "N/A"


def fmt_temp(val):
    try:
        return str(int(parse_val(val)))
    except Exception:
        return "N/A"


def find_device_name(root, group, sensor):
    """Return the name of the device node that contains group/sensor."""
    computer = root.get("Children", [{}])[0]
    for device in computer.get("Children", []):
        if find_in_group(device, group, sensor) is not None:
            return device.get("Text", "")
    return ""


def get_hw_info(data):
    cpu_name = find_device_name(data, "Temperatures", "CPU Package")[:40]
    gpu_raw = find_device_name(data, "Temperatures", "GPU Core")
    gpu_name = gpu_raw[:40] if gpu_raw else "No GPU"
    ram_gb = parse_val(find_under(data, "Total Memory", "Data", "Memory Used") or "0")
    ram_gb += parse_val(find_under(data, "Total Memory", "Data", "Memory Available") or "0")
    ram_name = f"RAM {ram_gb:.0f}GB"
    return cpu_name, gpu_name, ram_name


def fetch_json(url, timeout=0.9):
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return json.loads(response.read())


def is_lhm_available(timeout=0.9):
    try:
        fetch_json(LHM_URL, timeout=timeout)
        return True
    except Exception:
        return False


def unique_paths(paths):
    seen = set()
    result = []
    for path in paths:
        try:
            resolved = path.resolve()
        except Exception:
            resolved = path
        if resolved in seen:
            continue
        seen.add(resolved)
        result.append(path)
    return result


def find_lhm_executable():
    candidates = [
        ROOT_DIR / LHM_EXE_NAME,
        LIB_DIR / LHM_EXE_NAME,
        MANAGED_LHM_DIR / LHM_EXE_NAME,
    ]

    saved = load_config().get("lhm_exe_path")
    if saved:
        candidates.insert(0, Path(saved))

    program_files = os.environ.get("ProgramFiles")
    if program_files:
        candidates.append(Path(program_files) / "LibreHardwareMonitor" / LHM_EXE_NAME)

    program_files_x86 = os.environ.get("ProgramFiles(x86)")
    if program_files_x86:
        candidates.append(Path(program_files_x86) / "LibreHardwareMonitor" / LHM_EXE_NAME)

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        winget_root = Path(local_app_data) / "Microsoft" / "WinGet" / "Packages"
        if winget_root.exists():
            for package_dir in winget_root.glob("LibreHardwareMonitor.LibreHardwareMonitor_*"):
                candidates.extend(package_dir.rglob(LHM_EXE_NAME))

    if LIB_DIR.exists():
        candidates.extend(LIB_DIR.rglob(LHM_EXE_NAME))

    for path in unique_paths(candidates):
        if path.exists() and path.is_file():
            return path
    return None


def configure_lhm_web_server(exe_path):
    config_path = exe_path.with_suffix(".config")
    settings = {}

    if config_path.exists():
        try:
            tree = ET.parse(config_path)
            root = tree.getroot()
            app_settings = root.find("appSettings")
            if app_settings is not None:
                for child in app_settings.findall("add"):
                    key = child.get("key")
                    if key:
                        settings[key] = child.get("value", "")
        except ET.ParseError:
            settings = {}

    settings.update(
        {
            "runWebServerMenuItem": "true",
            "listenerIp": "+",
            "listenerPort": "8085",
            "authenticationEnabled": "false",
        }
    )

    root = ET.Element("configuration")
    app_settings = ET.SubElement(root, "appSettings")
    for key in sorted(settings):
        ET.SubElement(app_settings, "add", key=key, value=str(settings[key]))

    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    config_path.parent.mkdir(parents=True, exist_ok=True)
    tree.write(config_path, encoding="utf-8", xml_declaration=True)


def wait_for_lhm(timeout=20.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if is_lhm_available(timeout=1.5):
            return True
        time.sleep(1.0)
    return False


def start_lhm(exe_path):
    configure_lhm_web_server(exe_path)
    ret = ctypes.windll.shell32.ShellExecuteW(
        None, "runas", str(exe_path), None, str(exe_path.parent), 1
    )
    if ret <= 32:
        raise RuntimeError(f"Failed to launch LibreHardwareMonitor as administrator (code {ret}).")
    return wait_for_lhm()


def prompt_lhm_action():
    prompt = (
        "LibreHardwareMonitor not found / web server not active.\n"
        "  [D] Download to ./lib\n"
        "  [P] Provide path to existing installation\n"
        "  [S] Skip LHM\n"
        "Choice [D/P/S]: "
    )
    while True:
        try:
            choice = input(prompt).strip().lower()
        except EOFError:
            return "skip"

        if choice in {"d", "download"}:
            return "download"
        if choice in {"p", "path"}:
            return "path"
        if choice in {"s", "skip", ""}:
            return "skip"

        print("Unrecognized input. Type D, P, or S.")


def prompt_download_dir():
    try:
        raw = input(f"Download folder (Enter for default): [{MANAGED_LHM_DIR}]\n> ").strip().strip('"')
    except EOFError:
        return MANAGED_LHM_DIR
    return Path(raw) if raw else MANAGED_LHM_DIR
    while True:
        try:
            raw = input("Path to LibreHardwareMonitor.exe: ").strip().strip('"')
        except EOFError:
            return None

        path = Path(raw)
        if path.is_file() and path.name.lower() == LHM_EXE_NAME.lower():
            return path

        print(f"File not found or not {LHM_EXE_NAME}. Try again (or press Ctrl+C to exit).")


def download_lhm_release(target_dir):
    target_dir.mkdir(parents=True, exist_ok=True)

    request = urllib.request.Request(
        LHM_RELEASE_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "pc-monitoring-bootstrap",
        },
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        release = json.loads(response.read())

    asset = None
    for candidate in release.get("assets", []):
        download_url = candidate.get("browser_download_url", "")
        name = candidate.get("name", "")
        if name.lower().endswith(".zip") and download_url:
            asset = candidate
            break

    if asset is None:
        raise RuntimeError("LibreHardwareMonitor ZIP release asset not found.")

    archive_path = target_dir / asset["name"]
    print(f"Downloading {asset['name']}...")
    with urllib.request.urlopen(asset["browser_download_url"], timeout=60) as response, archive_path.open("wb") as output:
        output.write(response.read())

    print(f"Extracting to {target_dir}...")
    with zipfile.ZipFile(archive_path, "r") as archive:
        archive.extractall(target_dir)

    archive_path.unlink(missing_ok=True)

    exe_path = find_lhm_executable()
    if exe_path is None:
        raise RuntimeError("LibreHardwareMonitor.exe not found after extraction.")
    save_config({"lhm_exe_path": str(exe_path)})
    return exe_path


def find_lhm_pid():
    result = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {LHM_EXE_NAME}", "/FO", "CSV", "/NH"],
        capture_output=True, text=True, check=False,
    )
    for line in result.stdout.splitlines():
        parts = line.strip('"').split('","')
        if len(parts) >= 2 and parts[0] == LHM_EXE_NAME:
            try:
                return int(parts[1])
            except ValueError:
                pass
    return None


def stop_lhm():
    pid = find_lhm_pid()
    if pid is None:
        return
    try:
        choice = input("Stop LibreHardwareMonitor? [Y/n]: ").strip().lower()
    except EOFError:
        choice = "n"
    if choice not in {"y", "yes", ""}:
        return
    # Try without elevation first
    result = subprocess.run(
        ["taskkill", "/PID", str(pid), "/F"],
        capture_output=True, check=False,
    )
    if result.returncode == 0:
        print("LibreHardwareMonitor stopped.")
        return
    # LHM is running as admin — elevate taskkill via UAC
    ret = ctypes.windll.shell32.ShellExecuteW(
        None, "runas", "taskkill", f"/PID {pid} /F", None, 0
    )
    if ret > 32:
        print("LibreHardwareMonitor stopped.")
    else:
        print("Could not stop LibreHardwareMonitor. Please close it manually.")


def bootstrap_lhm():
    if is_lhm_available(timeout=1.2):
        print("LibreHardwareMonitor web server already available.")
        return True, False  # running but not managed by us

    exe_path = find_lhm_executable()
    if exe_path is not None:
        print(f"Trying to start LibreHardwareMonitor from {exe_path}...")
        try:
            if start_lhm(exe_path):
                print("LibreHardwareMonitor started and web server is ready.")
                return True, True
        except Exception as exc:
            print(f"Failed to start LibreHardwareMonitor: {exc}")

    choice = prompt_lhm_action()
    if choice == "skip":
        print("Skipping LibreHardwareMonitor. CPU/RAM/GPU will be N/A.")
        return False, False

    if choice == "path":
        exe_path = prompt_custom_path()
        if exe_path is not None:
            save_config({"lhm_exe_path": str(exe_path)})
            print(f"Trying to start LibreHardwareMonitor from {exe_path}...")
            try:
                if start_lhm(exe_path):
                    print("LibreHardwareMonitor started and web server is ready.")
                    return True, True
                print("LibreHardwareMonitor did not come online.")
            except Exception as exc:
                print(f"Failed to start LibreHardwareMonitor: {exc}")
        print("Continuing without LibreHardwareMonitor. CPU/RAM/GPU will be N/A.")
        return False, False

    try:
        exe_path = download_lhm_release(prompt_download_dir())
        print(f"Starting managed LibreHardwareMonitor from {exe_path}...")
        if start_lhm(exe_path):
            print("Managed LibreHardwareMonitor is ready.")
            return True, True
        print("LibreHardwareMonitor downloaded but web server did not come online.")
    except Exception as exc:
        print(f"Failed to download/start LibreHardwareMonitor: {exc}")

    print("Continuing without LibreHardwareMonitor. CPU/RAM/GPU will be N/A.")
    return False, False


class WindowsNetMonitor:
    def __init__(self):
        self.last_received = None
        self.last_sent = None
        self.last_timestamp = None

    def _read_totals(self):
        completed = subprocess.run(
            ["netstat", "-e"],
            capture_output=True,
            text=True,
            check=True,
        )

        for line in completed.stdout.splitlines():
            if line.strip().startswith("Bytes"):
                values = re.findall(r"\d+", line)
                if len(values) >= 2:
                    received = int(values[0])
                    sent = int(values[1])
                    return received, sent

        raise RuntimeError("Unable to parse 'netstat -e' output.")

    def sample(self):
        try:
            received, sent = self._read_totals()
        except Exception:
            return 0.0, 0.0

        now = time.monotonic()
        if self.last_timestamp is None:
            self.last_received = received
            self.last_sent = sent
            self.last_timestamp = now
            return 0.0, 0.0

        elapsed = max(now - self.last_timestamp, 0.001)
        delta_received = max(received - self.last_received, 0)
        delta_sent = max(sent - self.last_sent, 0)

        self.last_received = received
        self.last_sent = sent
        self.last_timestamp = now

        net_up = delta_sent / 1024 / 1024 / elapsed
        net_down = delta_received / 1024 / 1024 / elapsed
        return net_up, net_down


def read_lhm_metrics():
    data = fetch_json(LHM_URL, timeout=0.9)
    metrics = {
        "cpu_pct": fmt(find_in_group(data, "Load", "CPU Total")),
        "ram_pct": fmt(find_under(data, "Total Memory", "Load", "Memory")),
        "gpu_pct": fmt(find_in_group(data, "Load", "GPU Core")),
        "cpu_temp": fmt_temp(find_in_group(data, "Temperatures", "CPU Package")),
        "gpu_temp": fmt_temp(find_in_group(data, "Temperatures", "GPU Core")),
    }
    return data, metrics


def main():
    net_monitor = WindowsNetMonitor()
    lhm_enabled, lhm_managed = bootstrap_lhm()

    ser = serial.Serial(COM_PORT, BAUD_RATE)

    if lhm_enabled:
        try:
            hw_data, _ = read_lhm_metrics()
            hw_cpu, hw_gpu, hw_ram = get_hw_info(hw_data)
            print("=== Hardware ===")
            print(f"CPU: {hw_cpu}")
            print(f"GPU: {hw_gpu}")
            print(f"RAM: {hw_ram}")
            print("================")
        except Exception as exc:
            lhm_enabled = False
            print(f"LibreHardwareMonitor became unavailable during startup: {exc}")
            print("Continuing with Windows network counters and local clock only.")
    else:
        print("=== Fallback Mode ===")
        print("CPU: N/A")
        print("GPU: N/A")
        print("RAM: N/A")
        print("Network: Windows netstat")
        print("Clock: local system time")
        print("=====================")

    print("Running. Press Ctrl+C to stop.")
    try:
        while True:
            cpu_pct = ram_pct = gpu_pct = cpu_temp = gpu_temp = "N/A"
            if lhm_enabled:
                try:
                    _, metrics = read_lhm_metrics()
                    cpu_pct = metrics["cpu_pct"]
                    ram_pct = metrics["ram_pct"]
                    gpu_pct = metrics["gpu_pct"]
                    cpu_temp = metrics["cpu_temp"]
                    gpu_temp = metrics["gpu_temp"]
                except Exception as exc:
                    lhm_enabled = False
                    print(f"LibreHardwareMonitor lost: {exc}")
                    print("Switching to fallback mode.")

            net_up, net_down = net_monitor.sample()
            now = datetime.now().strftime("%H:%M:%S")

            line = f"{cpu_pct}|{cpu_temp}|{ram_pct}|{gpu_pct}|{gpu_temp}|{net_up:.2f}|{net_down:.2f}|{now}"
            ser.write((line + "\n").encode())
            print(line)

            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        ser.close()
        if lhm_managed:
            stop_lhm()


if __name__ == "__main__":
    main()