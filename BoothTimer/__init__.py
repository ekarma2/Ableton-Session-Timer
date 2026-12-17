# Live loads this folder as a control surface and calls create_instance.
# The import lives inside the function so the timing code can be tested
# outside Live, where the Live and _Framework modules don't exist.


def create_instance(c_instance):
    from .surface import BoothTimer

    return BoothTimer(c_instance)
