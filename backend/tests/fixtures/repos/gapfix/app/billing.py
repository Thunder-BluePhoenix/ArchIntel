def charge(amount):
    """Charge a customer.

    :param amount: the amount to charge
    :param currency: the ISO currency code
    """
    # docstring documents `currency`, which the signature does NOT have → DOCSTRING_DRIFT seed.
    # exported + no test → UNTESTED seed.
    return {"charged": amount}
