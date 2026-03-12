import uvicorn
import os
import sys

if __name__ == "__main__":
    # This ensures the current directory is added to Python's path
    sys.path.append(os.path.dirname(os.path.abspath(__file__)))
    
    from app.config import settings
    
    # Run Uvicorn
    # "app.main:app" means:
    # Look for folder 'app', file 'main.py', object 'app'
    uvicorn.run("app.main:app", host=settings.HOST, port=settings.PORT, reload=True)
