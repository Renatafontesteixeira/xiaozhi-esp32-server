import asyncio, ctypes as c, json, sys, time, types
from types import SimpleNamespace as NS
from websockets.asyncio.server import serve
from websockets.asyncio.client import connect
class Log:
    def bind(self, **kw): return self
    def debug(self, *a): pass
    info = debug
    def error(self, msg): raise AssertionError(msg)
def stub(name, **attrs):
    mod = types.ModuleType(name)
    vars(mod).update(attrs)
    sys.modules[name] = mod
stub('config.logger', setup_logging=Log)
stub('opuslib_next')
stub('core.utils.textUtils', check_emoji=lambda x:x)
stub('core.utils.util', audio_to_conn_data=None)
from core.handle.sendAudioHandle import sendAudioMessage, send_tts_message, SentenceType
lib = c.CDLL('libopus.so.0')
lib.opus_encoder_create.restype = c.c_void_p
lib.opus_decoder_create.restype = c.c_void_p
error = c.c_int()
enc = c.c_void_p(lib.opus_encoder_create(24000,1,2049,c.byref(error)))
assert error.value == 0
dec = c.c_void_p(lib.opus_decoder_create(24000,1,c.byref(error)))
assert error.value == 0
pcm = (c.c_int16*1440)(*(i%160*100-8000 for i in range(1440)))
out = (c.c_ubyte*4000)()
packets = []
for i in range(32):
    n=lib.opus_encode(enc,pcm,1440,out,len(out))
    assert n > 0
    packets.append(bytes(out[:n]))
async def server(ws):
    conn=NS(websocket=ws,logger=Log(),session_id='test',sentence_id='turn',config={},tts=NS(tts_audio_first_sentence=True),client_abort=False,conn_from_mqtt_gateway=False,calling=False,close_after_chat=False,clearSpeakStatus=lambda:None)
    await send_tts_message(conn,'start')
    await sendAudioMessage(conn,SentenceType.FIRST,packets,'Olá. Esta é uma resposta completa.','turn')
    await sendAudioMessage(conn,SentenceType.LAST,None,None,'turn')
async def main():
    async with serve(server,'127.0.0.1',0) as listener:
        async with connect(f'ws://127.0.0.1:{listener.sockets[0].getsockname()[1]}') as client:
            start=time.perf_counter()
            assert json.loads(await client.recv())['state']=='start'
            assert json.loads(await client.recv())['state']=='sentence_start'
            times=[]
            for expected in packets:
                packet=await client.recv()
                times.append(time.perf_counter())
                assert packet == expected
                assert lib.opus_decode(dec,packet,len(packet),pcm,1440,0)==1440
            assert json.loads(await client.recv())['state']=='stop'
            print(f'32 frames íntegros, 24 kHz/60 ms; início até primeiro={(times[0]-start)*1000:.1f} ms, primeiro até último={(times[-1]-times[0])*1000:.1f} ms, último até stop={(time.perf_counter()-times[-1])*1000:.1f} ms')
asyncio.run(asyncio.wait_for(main(),8))
