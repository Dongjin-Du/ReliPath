"""Keep the extracted directory read-only and give pythonw workers valid streams."""

import os
import sys

sys.dont_write_bytecode = True
for name in ("stdin", "stdout", "stderr"):
    if getattr(sys, name) is None:
        stream = open(os.devnull, "r" if name == "stdin" else "w", encoding="utf-8")
        setattr(sys, name, stream)
        setattr(sys, "__" + name + "__", stream)
