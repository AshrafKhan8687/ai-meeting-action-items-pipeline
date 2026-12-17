import os
import sys

# Taake "from main import app" aur "from core..." tests se bhi chal sake.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
