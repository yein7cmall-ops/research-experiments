"""Correct only a container mismatch in the archived interval call. Never refit or reselect."""
from agent.common import *
from unittest.mock import patch
import evaluate,cell
def grouped(left,right,y):
    assert isinstance(left[0],dict) and isinstance(right[0],dict) and len(left)==len(right)==len(y)
    return evaluate.interval([left],[right],y)
def audit():
    seal=sha(cell.CELL/'sealed.json')
    with patch.object(cell,'interval',grouped):result=cell.audit()
    assert seal==sha(cell.CELL/'sealed.json')
    return result
if __name__=='__main__':audit()
