"""Import the standard profiler before the historical script directory goes on sys.path."""
import cProfile,profile,runpy
from pathlib import Path
assert 'round15' not in profile.__file__
runpy.run_path(str(Path(__file__).with_name('run.py')),run_name='__main__')
