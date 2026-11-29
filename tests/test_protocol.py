import asyncio
import importlib.util
import pathlib
import sys
import unittest
from unittest.mock import patch

import aiohttp
from aiohttp import web

path = pathlib.Path(__file__).parents[1] / 'custom_components/edp_solar_local/protocol.py'
spec = importlib.util.spec_from_file_location('edp_protocol', path)
protocol = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = protocol
spec.loader.exec_module(protocol)

INFO = {'macAddr':'02:00:00:00:00:01','model':'4002','serialNumber':'DEMO','fwVer':'3.6.0','isThreePhase':True}
CONFIG = {'endpoints':[{'endpoint':4,'topology':'MODULOPRODUCAO'}, {'endpoint':1,'topology':'EMPTY'}]}
METERING = {'modules':[{'ep':'04','power_aminus':260,'energy_aminus':1934127,'voltage':232,'current':1.139,'power_factor':-0.98}, {'ep':'01','power_aminus':260}]}

class ProtocolTests(unittest.TestCase):
    def test_identity(self):
        self.assertEqual(protocol.normalize_mac(INFO['macAddr']), '020000000001')
        for host in ('8.8.8.8','127.0.0.1','192.168.1.1/path','https://192.168.1.1'):
            with self.assertRaises(ValueError):
                protocol.base_url(host)

    def test_topology(self):
        s=protocol.Snapshot()
        for k,v in [('info',INFO),('device_config',CONFIG),('metering',METERING)]:
            s.update(k,v)
        self.assertTrue(s.ready)
        self.assertEqual(s.topology, {'04':'MODULOPRODUCAO'})
        self.assertEqual(s.modules['04']['energy_aminus'],1934127)
        self.assertEqual(s.modules['04']['power_aminus'],260)
        self.assertNotIn('passwordRequired',s.info)

    def test_role_detection(self):
        for topology, expected in [({'04':'MODULOPRODUCAO'}, 'solar'), ({'01':'GERALBI'}, 'grid'), ({'02':'GERAL'}, 'home'), ({'02':'MODULOCONSUMO'}, 'load'), ({'02':'MODULOBI'}, 'bidirectional'), ({'01':'EMPTY'}, 'unknown'), ({'02':'GERAL','04':'MODULOPRODUCAO'}, 'mixed'), ({'02':'UNRECOGNIZED'}, 'unknown')]:
            self.assertEqual(protocol.meter_role(topology), expected)

    def test_missing_data(self):
        s=protocol.Snapshot()
        s.update('info',INFO); s.update('device_config',CONFIG)
        s.update('metering',{'modules':[{'ep':'04','power_aminus':float('nan')}]})
        self.assertFalse(s.ready)

class HTTPTests(unittest.IsolatedAsyncioTestCase):
    async def test_sse_and_keepalive(self):
        calls=[]
        async def stream(request):
            import json
            r=web.StreamResponse(headers={'Content-Type':'text/event-stream'})
            await r.prepare(request)
            for k,v in [('info',INFO),('device_config',CONFIG),('metering',METERING)]:
                await r.write(f'event:{k}\ndata: {json.dumps(v)}\n\n'.encode())
            await r.write_eof()
            return r
        async def keep(request):
            calls.append(await request.text()); return web.Response()
        app=web.Application(); app.router.add_get('/events',stream); app.router.add_post('/keepalive',keep)
        runner=web.AppRunner(app); await runner.setup()
        site=web.TCPSite(runner,'127.0.0.1',0); await site.start()
        port=site._server.sockets[0].getsockname()[1]
        try:
            with patch.object(protocol,'base_url',return_value=f'http://127.0.0.1:{port}'):
                async with aiohttp.ClientSession() as session:
                    s=await protocol.probe(session,'192.168.1.20')
                    self.assertTrue(s.ready)
                    self.assertEqual(calls,[])
                    await protocol.keepalive(session,'192.168.1.20')
                    self.assertEqual(calls,[''])
        finally:
            await runner.cleanup()

if __name__=='__main__': unittest.main()
