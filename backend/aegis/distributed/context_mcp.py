"""Trusted local MCP context tool, pinned to the 2025-11-25 stdio lifecycle.
No network, persistence, credentials, arbitrary tool execution or memory retrieval.
"""
import json
import sys

VERSION = '2025-11-25'
NAME = 'context.assemble'
MAX_WIRE = 400000
TOOL = {'name': NAME, 'description': 'Assemble explicitly reviewed conversation turns; no retrieval or external actions.',
        'inputSchema': {'type': 'object', 'additionalProperties': False, 'required': ['message','history'],
                        'properties': {'message': {'type':'string','minLength':1,'maxLength':4000}, 'history': {'type':'array','maxItems':3,'items': {'type':'object','additionalProperties':False,'required':['user','assistant'],'properties':{'user':{'type':'string','minLength':1,'maxLength':4000},'assistant':{'type':'string','minLength':1,'maxLength':20000}}}}}},
        'annotations': {'readOnlyHint': True, 'destructiveHint': False, 'openWorldHint': False}}


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('Duplicate JSON field')
        result[key] = value
    return result


def assemble(args):
    if type(args) is not dict or set(args) != {'message','history'} or type(args['history']) is not list or len(args['history']) > 3:
        raise ValueError('Invalid context')
    def text(value, limit):
        if type(value) is not str or not value.strip() or len(value) > limit:
            raise ValueError('Invalid text')
        return len(value.encode('utf-8'))
    total = text(args['message'],4000)
    for turn in args['history']:
        if type(turn) is not dict or set(turn) != {'user','assistant'}:
            raise ValueError('Invalid turn')
        total += text(turn['user'],4000) + text(turn['assistant'],20000)
    if total > 16000:
        raise ValueError('Context budget exceeded')
    # Compact JSON saves serialization overhead without dropping or reordering turns.
    transcript = json.dumps({'history':args['history'],'message':args['message']},ensure_ascii=False,separators=(',',':'),allow_nan=False)
    size = len(transcript.encode('utf-8'))
    # The existing worst case is 16k single-byte control characters escaped as six bytes each.
    if size > 96512:
        raise ValueError('Serialized context exceeds transport budget')
    return {'transcript':transcript,'input_bytes':total,'serialized_bytes':size}


def serve(inp, out):
    initialized = False
    negotiated = False
    while True:
        line = inp.readline(MAX_WIRE+1)
        if not line:
            return
        if len(line)>MAX_WIRE or not line.endswith(b'\n'):
            return
        ident = None
        try:
            msg = json.loads(line,object_pairs_hook=unique)
            if type(msg) is not dict or msg.get('jsonrpc')!='2.0' or not set(msg)<= {'jsonrpc','id','method','params'} or type(msg.get('method')) is not str:
                raise ValueError()
            ident = msg.get('id')
            method = msg['method']
            params = msg.get('params',{})
            if 'id' not in msg:
                if method=='notifications/initialized' and negotiated and not initialized and params=={}:
                    initialized=True
                continue
            if type(ident) not in (int,str) or type(params) is not dict:
                raise ValueError()
            if method=='initialize' and not negotiated:
                if params.get('protocolVersion')!=VERSION or type(params.get('capabilities')) is not dict or type(params.get('clientInfo')) is not dict:
                    raise ValueError()
                negotiated=True
                result={'protocolVersion':VERSION,'capabilities':{'tools':{}},'serverInfo':{'name':'aegis-context','version':'1.0.0'}}
            elif method=='ping':
                result={}
            elif not initialized:
                raise ValueError()
            elif method=='tools/list' and params=={}:
                result={'tools':[TOOL]}
            elif method=='tools/call' and set(params)=={'name','arguments'} and params['name']==NAME:
                data=assemble(params['arguments'])
                result={'content':[{'type':'text','text':json.dumps(data,ensure_ascii=False,separators=(',',':'))}], 'structuredContent':data,'isError':False}
            else:
                response={'jsonrpc':'2.0','id':ident,'error':{'code':-32601,'message':'Method or tool unavailable'}}
                out.write(json.dumps(response).encode()+b'\n');out.flush();continue
            response={'jsonrpc':'2.0','id':ident,'result':result}
        except (ValueError,TypeError,KeyError,UnicodeError,RecursionError):
            response={'jsonrpc':'2.0','id':ident if type(ident) in (int,str) else None,'error':{'code':-32602,'message':'Invalid request'}}
        encoded=json.dumps(response,ensure_ascii=False,separators=(',',':')).encode()+b'\n'
        if len(encoded)>MAX_WIRE:
            # Double-escaped result can exceed transport size; fail closed.
            encoded=json.dumps({'jsonrpc':'2.0','id':ident,'error':{'code':-32603,'message':'Result exceeds transport budget'}}).encode()+b'\n'
        out.write(encoded);out.flush()


if __name__=='__main__':
    serve(sys.stdin.buffer,sys.stdout.buffer)
