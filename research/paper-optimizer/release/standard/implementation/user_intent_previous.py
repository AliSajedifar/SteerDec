"""Read-only pinned V1.2 boundary (which itself pins V1.1). No inference."""
from pathlib import Path
import json, sys

if __name__ == '__main__':
    release = Path(sys.argv[1]).resolve()
    sys.path[:0] = [str(release/'implementation'), str(release/'code')]
    import user_intent_state as state
    request = json.load(sys.stdin)
    result = state.load_parent(request['path'], allow_own_active=request['allow_own_active'])
    print(json.dumps(result, default=str))
