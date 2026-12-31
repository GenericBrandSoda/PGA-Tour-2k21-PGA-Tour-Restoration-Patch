"""The two changes made to the computer: the game patch and the hosts file entry.
Both can be undone. The launcher also runs this file as administrator when needed."""
import ctypes, hashlib, os, shutil, subprocess, sys, traceback

HOST = "tgc4pc.hb-studios.com"
TAG = "# PGA Tour Restoration Patch"
# SHA-256 of the unmodified GameAssembly.dll this patch was made for (Steam build 515844).
ORIGINAL_SHA = "2d18bc89171eee0a1f30f5c0a808ffea1ae76fe639cf3f8d0811247af2e41f98"
OFFSETS = (15721008, 15720528)   # start of the two certificate checks
OLD = bytes.fromhex("4c8bdc")
NEW = bytes.fromhex("b001c3")    # "return true"

def dll_path(game):
    return os.path.join(game, "golf_Data", "GameAssembly.dll")

def read(path):
    with open(path, "rb") as f:
        return bytearray(f.read())

def is_patched(game):
    data = read(dll_path(game))
    return all(data[o:o + 3] == NEW for o in OFFSETS)

def patch(game):
    dll = dll_path(game)
    backup = dll + ".original"
    data = read(dll)
    if all(data[o:o + 3] == NEW for o in OFFSETS):
        return "The game is already patched."
    clean = bytearray(data)
    for o in OFFSETS:
        if clean[o:o + 3] == NEW:
            clean[o:o + 3] = OLD
    if hashlib.sha256(clean).hexdigest() != ORIGINAL_SHA:
        raise RuntimeError("This copy of GameAssembly.dll is not the version this patch was made for.\n"
                           "Nothing was changed. In Steam, use 'Verify integrity of game files' and try again.")
    if not os.path.exists(backup) or hashlib.sha256(read(backup)).hexdigest() != ORIGINAL_SHA:
        with open(backup, "wb") as f:
            f.write(clean)
    for o in OFFSETS:
        data[o:o + 3] = NEW
    with open(dll, "r+b") as f:
        f.write(data)
    return "Game patched. The original was saved as GameAssembly.dll.original"

def unpatch(game):
    dll = dll_path(game)
    backup = dll + ".original"
    if hashlib.sha256(read(dll)).hexdigest() == ORIGINAL_SHA:
        return "The game is already in its original state."
    if not os.path.exists(backup) or hashlib.sha256(read(backup)).hexdigest() != ORIGINAL_SHA:
        raise RuntimeError("No good backup was found. In Steam, use 'Verify integrity of game files' instead.")
    shutil.copyfile(backup, dll)
    return "Original game file restored."

def hosts_path():
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "drivers", "etc", "hosts")

def entry(line):
    """(address, names) for a hosts line; (None, []) for blanks and comments."""
    words = line.split(b"#")[0].split()
    if len(words) < 2:
        return None, []
    return words[0], [w.lower() for w in words[1:]]

def hosts_lines():
    try:
        with open(hosts_path(), "rb") as f:
            return f.read().splitlines(True)
    except FileNotFoundError:
        return []

def hosts_ok():
    for line in hosts_lines():
        address, names = entry(line)
        if HOST.encode() in names:       # Windows uses the first match
            return address == b"127.0.0.1"
    return False

def without_host(lines):
    """Removes our server name, keeping any other names on the same line."""
    kept = []
    for line in lines:
        address, names = entry(line)
        if HOST.encode() not in names:
            kept.append(line)
            continue
        others = [w for w in line.split(b"#")[0].split()[1:] if w.lower() != HOST.encode()]
        if others:
            kept.append(address + b" " + b" ".join(others) + b"\r\n")
    return kept

def write_hosts(lines):
    with open(hosts_path(), "wb") as f:
        f.write(b"".join(lines))

def hosts_add():
    if hosts_ok():
        return "The hosts file is already set."
    lines = without_host(hosts_lines())
    if lines and not lines[-1].endswith(b"\n"):
        lines[-1] += b"\r\n"
    write_hosts(lines + [f"127.0.0.1 {HOST} {TAG}\r\n".encode()])
    return "Hosts file updated."

def hosts_remove():
    old = hosts_lines()
    new = without_host(old)
    if new == old:
        return "The hosts file had no entry to remove."
    write_hosts(new)
    return "Hosts file entry removed."

ACTIONS = {"patch": patch, "unpatch": unpatch, "hosts-add": hosts_add, "hosts-remove": hosts_remove}

def run_elevated(action, args, result_file):
    """Runs one action as administrator (Windows asks first) and returns its message."""
    from ctypes import wintypes

    class Info(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR),
                    ("lpParameters", wintypes.LPCWSTR), ("lpDirectory", wintypes.LPCWSTR),
                    ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY), ("dwHotKey", wintypes.DWORD),
                    ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]

    if os.path.exists(result_file):
        os.remove(result_file)
    parts = [os.path.abspath(__file__), result_file, action] + list(args)
    info = Info(cbSize=ctypes.sizeof(Info), fMask=0x40, lpVerb="runas", lpFile=sys.executable,
                lpParameters=subprocess.list2cmdline(["-I", "-B"] + parts), nShow=0)
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)):
        raise RuntimeError("Administrator permission was not given, so nothing was changed.")
    kernel = ctypes.windll.kernel32
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.WaitForSingleObject(info.hProcess, 0xFFFFFFFF)
    kernel.CloseHandle(info.hProcess)
    try:
        with open(result_file, encoding="utf-8") as f:
            status, message = f.read().split("\n", 1)
        os.remove(result_file)
    except (OSError, ValueError):
        raise RuntimeError("The administrator step did not finish. Antivirus software may have blocked it.")
    if status != "ok":
        raise RuntimeError(message)
    return message

if __name__ == "__main__":
    result_file, action, args = sys.argv[1], sys.argv[2], sys.argv[3:]
    try:
        text = "ok\n" + ACTIONS[action](*args)
    except PermissionError:
        text = ("error\nWindows would not allow the change. Close the game and try again. "
                "Antivirus software may also be blocking it.")
    except Exception as e:
        text = "error\n" + (str(e) or traceback.format_exc())
    with open(result_file, "w", encoding="utf-8") as f:
        f.write(text)
