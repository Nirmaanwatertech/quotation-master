import pytest
from services.names import company_name, person_name, tidy_state


@pytest.mark.parametrize('typed,shown', [('HARSH MOHITE', 'Harsh Mohite'), ('harsh  mohite ', 'Harsh Mohite'), ('hARSH', 'Harsh'), ('MR. MITUL JI', 'Mr. Mitul Ji'),
    ('DR. A.K. SHARMA', 'Dr. A.K. Sharma'), ('RK Sharma', 'RK Sharma'), ("d'souza", "D'Souza"), ('Ronald McDonald', 'Ronald McDonald'), ('हर्ष मोहिते', 'हर्ष मोहिते'), ('', ''), (None, '')])
def test_person(typed, shown):
    assert person_name(typed) == shown


@pytest.mark.parametrize('typed,shown', [('MARICO LIMITED', 'Marico Limited'), ('marico', 'Marico'), ('SUN PHARMA PVT. LTD.', 'Sun Pharma Pvt. Ltd.'), ('NGPL', 'NGPL'), ('ACG Pharma', 'ACG Pharma'),
    ('RO PLANT 250 KLD', 'RO Plant 250 KLD'), ("men's wear", "Men's Wear"), ('KOTHARI GROUP\nunit two', 'Kothari Group\nUnit Two')])
def test_company(typed, shown):
    assert company_name(typed) == shown
    assert company_name(shown) == shown


def test_box_is_rewritten():
    state = {'a': 'HARSH MOHITE'}
    tidy_state(state, 'a', person_name)
    tidy_state(state, 'missing', person_name)
    assert state == {'a': 'Harsh Mohite'}
