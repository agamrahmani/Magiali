import random

from magiali.sampler import contrast_of, sample_scenario


def test_shelf_complaints_are_always_about_paying_more():
    rng = random.Random(0)
    for i in range(500):
        s = sample_scenario(rng, "SHELF_VS_REGISTER", i, p_missing=0)
        for scn in (s, contrast_of(rng, s)):
            if scn:
                assert scn["facts"]["register_price"] > scn["facts"]["shelf_price"]
