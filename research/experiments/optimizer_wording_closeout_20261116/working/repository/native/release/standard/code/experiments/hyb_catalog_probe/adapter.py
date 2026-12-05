"""Private module instances expose inherited routines without changing their globals/files."""
import importlib.util
from pathlib import Path

def inherited(name):
    path=Path(__file__).resolve().parents[1]/'semantic_feasible_hybrid'/(name+'.py')
    spec=importlib.util.spec_from_file_location('experiments.semantic_feasible_hybrid._catprobe_'+name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
