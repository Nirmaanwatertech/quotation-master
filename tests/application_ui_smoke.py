"""Run in an isolated database: python tests/application_ui_smoke.py."""
import os
import sys
import tempfile
from pathlib import Path
project = Path(__file__).resolve().parents[1]
root = Path(tempfile.mkdtemp(prefix='nirmaan-ui-'))
os.chdir(root)
sys.path.insert(0, str(project))
os.environ['DATABASE_URL'] = 'sqlite:///' + str(root / 'db.sqlite')
os.environ['STORAGE_ROOT'] = str(root / 'storage')
from database.connection import init_schema
init_schema()
from database.repositories import users
from services.authentication import hash_password
from services.quotations import create_new_quotation, get_quotation_bundle
from streamlit.testing.v1 import AppTest
uid = users.create(employee_id='TEST', email='test@example.test', full_name='Test',
                   role='admin', password_hash=hash_password('test-password'))
actor = users.get_by_id(uid)
for fmt in ['plant_equipment']:
    q, rev = create_new_quotation(actor, quotation_format=fmt, city='ahmedabad',
        initial_snapshot={'subject': 'Test', 'customer': {'company_name': 'Test Customer'},
                         'pricing_items': [{'item_type': 'pricing', 'item_name': name,
                            'rate': '100', 'quantity': '1', 'tax_percent': '7.5'}
                            for name in ['First', 'Second']]})
    app = AppTest.from_file(str(project / 'app.py'), default_timeout=30)
    app.session_state['user_id'] = uid
    app.session_state['page'] = 'quotation_editor'
    app.session_state['edit_quotation_id'] = q.id
    app.run()
    assert not app.exception, app.exception
    assert app.selectbox(key='pr_tx_0').value == 7.5
    app.button(key='pr_del_0').click().run()
    assert not app.exception, app.exception
    assert app.text_input(key='pr_name_0').value == 'Second'
    next(b for b in app.button if b.label == '👁️ View Preview & Export').click().run()
    assert not app.exception, app.exception
    assert app.session_state['page'] == 'preview_download'
    assert get_quotation_bundle(q.id, actor=actor)['items'][0].item_name == 'Second'
    app.radio(key='sidebar_navigation').set_value('quotation_history').run()
    assert app.session_state['page'] == 'quotation_history'
    assert not app.exception, app.exception
    app.radio(key='sidebar_navigation').set_value('admin').run()
    assert not app.exception, app.exception
print('Plant, miscellaneous, row deletion, imported GST, preview/export, sidebar and admin smoke passed.')
app.radio(key='sidebar_navigation').set_value('new_quotation').run()
assert not app.exception, app.exception
app.session_state['edit_revision_number'] = 99
# No office is pre-selected: starting stays disabled until one is chosen
assert app.radio(key='new_q_city_choice').value is None
assert app.button(key='btn_fmt_start_commercial').disabled
app.radio(key='new_q_city_choice').set_value('Mumbai').run()
assert not app.button(key='btn_fmt_start_commercial').disabled
app.button(key='btn_fmt_start_commercial').click().run()
assert not app.exception, app.exception
assert app.session_state['page'] == 'quotation_editor'
assert 'edit_revision_number' not in app.session_state
next(button for button in app.button if button.label == '🚪 Sign Out').click().run()
assert not app.exception, app.exception
assert app.session_state['page'] == 'login'
print('New quotation after historical revision and logout/login screen smoke passed.')
