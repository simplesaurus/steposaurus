import atexit as _atexit
import os as _os
import shutil as _shutil
import tempfile as _tempfile

# Everything the tests make goes in one folder, deleted when they finish, and
# they never touch the real ~/.steposaurus (kept work folders, installs).
_root = _tempfile.mkdtemp(prefix="steposaurus-tests-")
_tempfile.tempdir = _root
_os.environ["STEPOSAURUS_HOME"] = _os.path.join(_root, "home")
_atexit.register(_shutil.rmtree, _root, True)
