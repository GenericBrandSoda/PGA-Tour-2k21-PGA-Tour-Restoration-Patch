"""Copies the built-in course information out of your own copy of the game (read only)."""
import os, shutil

def raw_bytes(asset):
    script = getattr(asset, "m_Script", None)
    if script is None:
        script = getattr(asset, "script", b"")
    if isinstance(script, str):
        script = script.encode("utf-8", "surrogateescape")
    return bytes(script)

def ready(out):
    return os.path.isdir(out) and any(n.endswith("-meta.bin") for n in os.listdir(out))

def export(game, out):
    """Fills the folder `out` and returns how many files were written."""
    import UnityPy
    data = os.path.join(game, "golf_Data")
    env = UnityPy.load(os.path.join(data, "globalgamemanagers"), os.path.join(data, "resources.assets"))
    # The ResourceManager lists the path of every built-in file.
    paths = {}
    for obj in env.objects:
        if obj.type.name != "ResourceManager":
            continue
        entries = obj.read().m_Container
        for path, ptr in (entries.items() if hasattr(entries, "items") else entries):
            number = getattr(ptr, "file_id", getattr(ptr, "m_FileID", 0))
            pid = getattr(ptr, "path_id", getattr(ptr, "m_PathID", None))
            if number:
                target = obj.assets_file.externals[number - 1]
                if target.path.lower().endswith("resources.assets"):
                    paths.setdefault(pid, []).append(path)
    partial = out + ".partial"
    shutil.rmtree(partial, ignore_errors=True)
    os.makedirs(partial)
    count = 0
    for obj in env.objects:
        if obj.type.name != "TextAsset" or not obj.assets_file.name.lower().endswith("resources.assets"):
            continue
        for full in (p.lower() for p in paths.get(obj.path_id, [])):
            kind, _, base = full.rpartition("/")
            if kind.endswith(("coursedescription", "coursemetadata")):
                with open(os.path.join(partial, base + ".bin"), "wb") as f:
                    f.write(raw_bytes(obj.read()))
                count += 1
    if not ready(partial):
        shutil.rmtree(partial, ignore_errors=True)
        raise RuntimeError("No course files were found in the game.")
    shutil.rmtree(out, ignore_errors=True)
    os.replace(partial, out)
    return count
