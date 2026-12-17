import asyncio
import pytest
from app.services import lockfile_verdict as svc
from app.rpc import UpstreamError

class R:
    def __init__(self,status,data): self.status_code=status;self._d=data;self.text=str(data);self.headers={}
    def json(self): return self._d
class Client:
    def __init__(self,osv_status=200): self.osv_status=osv_status
    async def get(self,url,**kw):
        if 'cisa' in url: return R(200,{'catalogVersion':'test','vulnerabilities':[{'cveID':'CVE-2020-1','dateAdded':'2020-01-01'}]})
        return R(200,{'id':'PYSEC-1','aliases':['CVE-2020-1'],'summary':'fixture','modified':'2020-01-01'})
    async def post(self,url,**kw):
        if self.osv_status!=200: return R(self.osv_status,'rate limit')
        return R(200,{'results':[{'vulns':[{'id':'PYSEC-1'}]}]})

def test_kev_join_and_unpinned_indeterminate():
    svc.clear_cache()
    out=asyncio.run(svc.lockfile_verdict(Client(),'requirements.txt','requests==2.19.1\nflask>=2\n'))
    assert out['verdict']=='known_exploited'
    assert out['counts']['indeterminate']==1

def test_429_hard_stop():
    svc.clear_cache()
    with pytest.raises(UpstreamError): asyncio.run(svc.lockfile_verdict(Client(429),'requirements.txt','requests==2.19.1\n'))

def test_caps():
    with pytest.raises(ValueError): svc.parse_lockfile('requirements.txt','x'*2000001)
