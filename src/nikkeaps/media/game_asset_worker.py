"""Run asset parsing outside the Qt process and publish a result report."""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path
import traceback

from ..data import read_object
from .game_source import resource_cache, write_json


@contextmanager
def worker_lock(root):
    import msvcrt

    cache = resource_cache(root)
    cache.mkdir(parents=True, exist_ok=True)
    with (cache / "import.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise RuntimeError("已有一个素材导入任务正在运行。") from error
        yield


def run(root, request):
    result = {}
    def progress(message):
        if request.with_suffix(".cancel").is_file():
            raise InterruptedError("已停止素材导入。")
        print(message, flush=True)

    with request.with_suffix(".log").open("w", encoding="utf-8", buffering=1) as log:
        with redirect_stdout(log), redirect_stderr(log):
            try:
                from .game_import import import_library, import_role_spine

                job = read_object(request)
                with worker_lock(root):
                    if job["action"] == "library":
                        game = Path(job["game"]).resolve()
                        decoder = Path(job["decoder"]).resolve() if job["decoder"] else None
                        if decoder is not None and (decoder.suffix.lower() != ".exe" or not decoder.is_file()):
                            raise ValueError("找不到选定的本机转换器。")
                        result = import_library(root, game, decoder, progress)
                    elif job["action"] == "spine":
                        result = import_role_spine(root, job["role"], job["pose"], progress)
                    else:
                        raise ValueError("无法识别素材导入任务。")
            except Exception as error:
                traceback.print_exc()
                result = {"error": str(error) or type(error).__name__}
    write_json(request.with_suffix(".result.json"), result)
    return int("error" in result)
