def verify_token(token):
    return _decode(token)


def _decode(token):
    # private, but it IS called by verify_token → not an orphan
    return {"sub": token}


def _dead_helper():
    # private and never referenced anywhere → ORPHAN seed
    return 42
