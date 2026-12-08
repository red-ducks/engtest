def create_user():
    payload = {}
    try:
        return payload["email"]
    except KeyError as cause:
        raise ValueError("invalid user") from cause
