"""支持 `python -m exampdf_box` 启动命令行接口。"""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
