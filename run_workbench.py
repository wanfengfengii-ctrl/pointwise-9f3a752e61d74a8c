import argparse
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from bench.pages import create_bench_server
from issue.pages import create_teacher_server
from workbench import Page, Problem, create_server, database, link, section


def main():
    parser = argparse.ArgumentParser(description="青槐拼布展工作台")
    parser.add_argument("--host", default="127.0.0.1", choices=["127.0.0.1"])
    parser.add_argument("--port", default=8060, type=int)
    parser.add_argument("--state-dir", type=Path, help="使用指定目录保留两个站点的库")
    args = parser.parse_args()
    with ExitStack() as stack:
        state = args.state_dir
        if state is None:
            state = Path(stack.enter_context(TemporaryDirectory(prefix="quilt-workbench-")))
        else:
            state.mkdir(parents=True, exist_ok=True)
        teacher = stack.enter_context(create_teacher_server(state / "teacher.sqlite", seed=True))
        bench = stack.enter_context(create_bench_server(state / "bench.sqlite"))
        stations = {"teacher": f"http://{args.host}:{teacher.server_port}/",
                    "bench": f"http://{args.host}:{bench.server_port}/"}

        def landing(conn, request):
            if (request.method, request.path) != ("GET", "/"):
                raise Problem(404, "未知工作台入口")
            body = f'<nav>{link("教师校缝台", stations["teacher"])}{link("离线试缝桌", stations["bench"])}</nav>'
            return Page("青槐社区拼布展", section("办理台面", body), stations)

        hub = stack.enter_context(create_server("拼布展 · 入口", lambda: database(":memory:"), landing, args.port))
        for server in (teacher, bench):
            worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1})
            worker.start()
            stack.callback(worker.join)
            stack.callback(server.shutdown)
        print(f"http://{args.host}:{hub.server_port}/", flush=True)
        try:
            hub.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    main()
