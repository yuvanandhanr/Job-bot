import os
import sys
import stat

def install_pre_push_hook():
    print("Installing pre-push Git hook...")
    
    # Target path for the git hooks directory
    git_dir = os.path.join(os.getcwd(), ".git")
    if not os.path.exists(git_dir):
        print("Error: .git directory not found. Please run 'git init' first.")
        sys.exit(1)
        
    hooks_dir = os.path.join(git_dir, "hooks")
    if not os.path.exists(hooks_dir):
        os.makedirs(hooks_dir)
        
    hook_path = os.path.join(hooks_dir, "pre-push")
    
    # Hook script content (Bash/Sh compatible, works inside Git Bash on Windows as well as Unix)
    hook_content = """#!/bin/sh
# Git pre-push hook to validate the pipeline tests before pushing code.

echo "=================================================="
echo "Running Pre-push Test Verification..."
echo "=================================================="

python test_pipeline.py

RESULT=$?
if [ $RESULT -ne 0 ]; then
    echo "=================================================="
    echo "ERROR: Test pipeline failed (Exit code $RESULT)."
    echo "Push aborted. Please fix the tests before pushing."
    echo "=================================================="
    exit 1
fi

echo "=================================================="
echo "SUCCESS: Pre-push verification passed."
echo "=================================================="
exit 0
"""

    with open(hook_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(hook_content)
        
    # Make hook file executable (chmod +x equivalent)
    try:
        current_mode = os.stat(hook_path).st_mode
        os.chmod(hook_path, current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        print(f"Hook installed successfully at: {hook_path}")
    except Exception as e:
        print(f"Warning: Could not set executable permissions on the hook: {e}")
        print("You may need to manually run: chmod +x .git/hooks/pre-push")

if __name__ == "__main__":
    install_pre_push_hook()
