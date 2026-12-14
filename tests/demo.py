import os
import runpy
import tempfile
from pathlib import Path
app = runpy.run_path('demo/overview.py')
with tempfile.TemporaryDirectory() as d:
    base = Path(d)
    def render():
        return app['page'](base).decode()
    def put(role,login,mode='DEMO'):
        p=base/role/'MQL5/Files/twosides.tsv'
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(f'{mode}\t{login}\tBroker<1>\tUSD\t6000.00\t5999.50\t1\tXAUUSD\r\n')
        return p
    assert 'انتظار' in render()
    put('Prop',12345678)
    put('Personal',12345678)
    assert 'تکراری' in render()
    p=put('Personal',98765432)
    assert 'دو دموی متصل' in render() and '12345678' not in render() and 'Broker&lt;' in render()
    os.utime(p,(1,1))
    assert 'انتظار' in render()
    put('Personal',98765432,'REAL')
    assert '5432' not in render()
    p.write_text('broken')
    assert 'انتظار' in render()
print('PASS demo overview')
