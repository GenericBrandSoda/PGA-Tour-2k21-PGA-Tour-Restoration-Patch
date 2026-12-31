"""PGA Tour Restoration Patch: the one program you run."""
import json, os, re, socket, subprocess, sys, traceback

APP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP)
DATA = os.environ.get("PGA_DATA") or os.path.join(os.path.dirname(APP), "userdata")
os.environ["PGA_DATA"] = DATA
CONFIG = os.path.join(DATA, "config.json")
COURSES = os.path.join(DATA, "found_courses")
APP_ID = "1016120"      # PGA TOUR 2K21 on Steam
GAME_NAME = "PGA TOUR 2K21"

import gamepatch

def quiet_console():
    """Stops a mouse click from freezing the window (and with it the server)."""
    if os.name != "nt":
        return
    import ctypes
    kernel = ctypes.windll.kernel32
    kernel.GetStdHandle.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(kernel.GetStdHandle(-10))
    mode = ctypes.c_uint32()
    if kernel.GetConsoleMode(handle, ctypes.byref(mode)):
        kernel.SetConsoleMode(handle, (mode.value & ~0x40) | 0x80)

def is_game(folder):
    return bool(folder) and os.path.isfile(gamepatch.dll_path(folder))

def steam_folders():
    found = []
    try:
        import winreg
        for hive, key, value in (
                (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath")):
            try:
                with winreg.OpenKey(hive, key) as handle:
                    found.append(os.path.normpath(winreg.QueryValueEx(handle, value)[0]))
            except OSError:
                pass
    except ImportError:
        pass
    found.append(os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "Steam"))
    return found

def libraries():
    for steam in steam_folders():
        yield steam
        try:
            with open(os.path.join(steam, "steamapps", "libraryfolders.vdf"), encoding="utf-8",
                      errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        # New format: "path" "D:\\Games". Old format: "1" "D:\\Games".
        for match in re.finditer(r'"(?:path|\d+)"\s+"([^"]*[\\/][^"]*)"', text):
            yield match.group(1).replace("\\\\", "\\")

def saved_game():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            return json.load(f)["game"]
    except (OSError, ValueError, KeyError):
        return None

def remember(game):
    os.makedirs(DATA, exist_ok=True)
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump({"game": game}, f)

def ask_for_game():
    print("\nPaste the game's folder. In Steam: right-click the game > Manage > Browse local files,")
    print("then click the address bar of the window that opens and copy it.")
    while True:
        folder = input("Game folder (blank to cancel): ").strip().strip('"')
        if not folder:
            return None
        folder = os.path.normpath(folder)
        if is_game(folder):
            remember(folder)
            return folder
        print("golf_Data\\GameAssembly.dll is not in that folder. Try again.")

def find_game():
    if is_game(saved_game()):
        return saved_game()
    for library in libraries():
        folder = os.path.join(library, "steamapps", "common", GAME_NAME)
        if is_game(folder):
            remember(folder)
            return folder
    print("\nThe game was not found automatically.")
    return ask_for_game()

def change(action, *args):
    """Runs a patch or hosts change, asking for administrator rights only if needed."""
    try:
        return gamepatch.ACTIONS[action](*args)
    except PermissionError:
        print("Windows needs your permission for this step. Choose Yes in the box that appears.")
        os.makedirs(DATA, exist_ok=True)
        return gamepatch.run_elevated(action, args, os.path.join(DATA, "admin_result.txt"))

def port_free():
    probe = socket.socket()
    try:
        probe.bind(("127.0.0.1", 443))
        probe.listen(1)
        return True
    except OSError:
        return False
    finally:
        probe.close()

def start_game():
    print("\n" + "=" * 70)
    print("READY. Starting the game through Steam...")
    print("KEEP THIS WINDOW OPEN while you play. Close it after you quit the game.")
    print("=" * 70 + "\n")
    if os.environ.get("PGA_NO_GAME"):
        return
    try:
        os.startfile("steam://rungameid/" + APP_ID)
    except OSError:
        print("Could not start the game automatically. Start it from Steam now.")

def play():
    game = find_game()
    if not game:
        return
    print("\nGame folder:", game)
    if not port_free():
        print("\nPort 443 is already in use. Is this program already running in another window?")
        print("If not, see 'Port 443 is already in use' in the README.")
        return
    print(change("patch", game))
    print(change("hosts-add"))
    if not gamepatch.hosts_ok():
        print("\nThe hosts file entry did not stick. See 'Hosts file' in the README.")
        return
    import courses
    if not courses.ready(COURSES):
        print("\nFirst run: copying course information from your game. This can take a few minutes...")
        print("Copied %d course files." % courses.export(game, COURSES))
    import server
    try:
        server.run(on_ready=start_game)
    except OSError as e:
        print("\nThe server could not start:", e)

def results():
    if not port_free():
        print("\nClose the game and any other window of this program first.")
        return
    import stats
    stats.main()

def undo():
    print("\nThis removes the game patch and the hosts file entry.")
    print("Your career save and everything in the userdata folder are kept.")
    if input("Type YES to continue: ").strip().upper() != "YES":
        return
    game = find_game()
    if game:
        print(change("unpatch", game))
    print(change("hosts-remove"))

def main():
    quiet_console()
    while True:
        print("\n  PGA TOUR RESTORATION PATCH\n")
        print("  1  Play (just press Enter)")
        print("  2  Rebuild results for events finished before installing")
        print("  3  Undo the patch")
        print("  4  Choose the game folder")
        print("  Q  Quit")
        choice = input("\nChoice: ").strip().lower() or "1"
        if choice == "q":
            return
        action = {"1": play, "2": results, "3": undo, "4": ask_for_game}.get(choice)
        if not action:
            continue
        try:
            action()
        except (RuntimeError, PermissionError) as e:
            print("\nPROBLEM:", e)
            if isinstance(e, PermissionError):
                print("Close the game and try again.")
        except Exception:
            os.makedirs(DATA, exist_ok=True)
            with open(os.path.join(DATA, "error.log"), "a", encoding="utf-8") as f:
                f.write(traceback.format_exc() + "\n")
            traceback.print_exc()
            print("\nSomething went wrong. Details were saved to userdata\\error.log")
        if choice == "1":
            return

if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit(0)
    input("\nPress Enter to close.")
