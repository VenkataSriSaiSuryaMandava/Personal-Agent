"""Allowlisted MCP socket and stdio host. No model-selected commands or arbitrary servers."""
import json
import os
import select
import socket
from aegis.distributed.context_server import ADDRESS, check_peer
from aegis.distributed.skills import reviewed_tool
import subprocess
import sys
import time
from pathlib import Path
from threading import BoundedSemaphore

from aegis.distributed import context_mcp as protocol
from aegis.security.gateway import ProviderUnavailable

SLOTS = BoundedSemaphore(4)


def assemble_context(payload):
    return invoke("context-assembly", {"message": payload.message, "history": [turn.model_dump() for turn in payload.history]})["transcript"]


def invoke(skill, arguments):
    if not SLOTS.acquire(blocking=False):
        raise ProviderUnavailable('Context service busy')
    child = connection = None
    try:
        tool = reviewed_tool(skill)
        expected = protocol.assemble(arguments)
        deadline = time.monotonic() + 3
        if os.getenv('AEGIS_CONTEXT_SERVICE') == '1':
            if os.getenv('AEGIS_RUNTIME_MODE') != 'private' or os.getenv('AEGIS_PUBLIC_DEMO') == '1':
                raise ValueError()
            connection = socket.socket(socket.AF_UNIX)
            connection.settimeout(2)
            connection.connect(ADDRESS)
            check_peer(connection)
            infd = outfd = connection.fileno()
        else:
            child = subprocess.Popen(
                [sys.executable, '-I', str(Path(protocol.__file__).resolve())],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env={}, cwd='/', close_fds=True)
            infd, outfd = child.stdin.fileno(), child.stdout.fileno()
        os.set_blocking(infd,False);os.set_blocking(outfd,False)
        buffered=bytearray()
        def remaining():
            value=deadline-time.monotonic()
            if value<=0: raise TimeoutError()
            return value
        def send(method,params,ident=None):
            msg={'jsonrpc':'2.0','method':method,'params':params}
            if ident is not None: msg['id']=ident
            raw=json.dumps(msg,ensure_ascii=False,separators=(',',':')).encode()+b'\n'
            if len(raw)>protocol.MAX_WIRE: raise ValueError()
            while raw:
                if not select.select([], [infd], [], remaining())[1]: raise TimeoutError()
                raw=raw[os.write(infd,raw):]
        def receive(ident):
            while b'\n' not in buffered:
                if not select.select([outfd], [], [], remaining())[0]: raise TimeoutError()
                chunk=os.read(outfd,8192)
                if not chunk: raise ValueError()
                buffered.extend(chunk)
                if len(buffered)>protocol.MAX_WIRE: raise ValueError()
            line,_,tail=buffered.partition(b'\n');buffered[:]=tail
            response=json.loads(line,object_pairs_hook=protocol.unique)
            if type(response) is not dict or set(response)!={'jsonrpc','id','result'} or response['jsonrpc']!='2.0' or type(response['id']) is not int or response['id']!=ident:
                raise ValueError()
            return response['result']
        send('initialize',{'protocolVersion':protocol.VERSION,'capabilities':{},'clientInfo':{'name':'aegis-owner-backend','version':'1.0.0'}},1)
        init=receive(1)
        if init!={'protocolVersion':protocol.VERSION,'capabilities':{'tools':{}},'serverInfo':{'name':'aegis-context','version':'1.0.0'}}: raise ValueError()
        send('notifications/initialized',{})
        send('tools/list',{},2)
        if receive(2)!={'tools':[protocol.TOOL]}: raise ValueError()
        send('tools/call',{'name':tool,'arguments':arguments},3)
        result=receive(3)
        if type(result) is not dict or set(result)!={'content','structuredContent','isError'} or result['isError'] is not False: raise ValueError()
        data=result['structuredContent']
        # The worker is not allowed to add, omit or transform reviewed user data.
        if (data != expected or type(data["input_bytes"]) is not int
                or type(data["serialized_bytes"]) is not int):
            raise ValueError()
        if result['content']!=[{'type':'text','text':json.dumps(data,ensure_ascii=False,separators=(',',':'))}]: raise ValueError()
        return expected
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError,subprocess.SubprocessError):
        raise ProviderUnavailable('Context service unavailable') from None
    finally:
        try:
            if connection is not None:
                connection.close()
            if child is not None:
                try:
                    if child.poll() is None:
                        child.kill()
                    child.wait(timeout=2)
                finally:
                    child.stdin.close()
                    child.stdout.close()
        finally:
            SLOTS.release()
