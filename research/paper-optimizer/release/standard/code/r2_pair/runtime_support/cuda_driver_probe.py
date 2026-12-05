"""No-weight CUDA Driver API probe, executed only in a fresh owned subprocess."""
import ctypes,json,sys,uuid
from pathlib import Path

def main():
    result=dict(status='CUDA_DRIVER_LIBRARY_UNAVAILABLE',library='libcuda.so.1',devices=[])
    try:
        driver=ctypes.CDLL('libcuda.so.1')
        result['resolved_libraries']=sorted({str(Path(line.split()[-1]).resolve()) for line in Path('/proc/self/maps').read_text().splitlines()
            if len(line.split())>=6 and Path(line.split()[-1]).name.startswith('libcuda.so')})
        if not result['resolved_libraries'] or any('stubs' in Path(p).parts for p in result['resolved_libraries']):
            raise ValueError('DRIVER_RESOLUTION_NOT_ESTABLISHED')
        driver.cuInit.argtypes=[ctypes.c_uint];driver.cuInit.restype=ctypes.c_int
        result['cuInit']=driver.cuInit(0)
        result['status']='CUDA_DRIVER_INITIALIZATION_FAILED'
        if result['cuInit']!=0:raise ValueError('cuInit='+str(result['cuInit']))
        count=ctypes.c_int();driver.cuDeviceGetCount.argtypes=[ctypes.POINTER(ctypes.c_int)]
        rc=driver.cuDeviceGetCount(ctypes.byref(count));result['cuDeviceGetCount']=rc
        result['status']='CUDA_DEVICE_DISCOVERY_FAILED'
        if rc or not 0<count.value<=64:raise ValueError('cuDeviceGetCount='+str(rc)+' count='+str(count.value))
        driver.cuDeviceGet.argtypes=[ctypes.POINTER(ctypes.c_int),ctypes.c_int]
        driver.cuDeviceGetName.argtypes=[ctypes.c_char_p,ctypes.c_int,ctypes.c_int]
        driver.cuDeviceGetUuid.argtypes=[ctypes.c_void_p,ctypes.c_int]
        for index in range(count.value):
            device=ctypes.c_int();name=ctypes.create_string_buffer(256);uid=ctypes.create_string_buffer(16)
            codes=[driver.cuDeviceGet(ctypes.byref(device),index)]
            codes.extend([driver.cuDeviceGetName(name,len(name),device),driver.cuDeviceGetUuid(uid,device)])
            if any(codes):raise ValueError('CUDA_DEVICE_METADATA:'+str(codes))
            result['devices'].append(dict(index=index,name=name.value.decode('utf-8',errors='replace'),uuid='GPU-'+str(uuid.UUID(bytes=uid.raw))))
        if not any(d['uuid'].lower()==sys.argv[1].lower() for d in result['devices']):raise ValueError('ADMITTED_GPU_NOT_DISCOVERED')
        result['status']='PASS'
    except Exception as exc:
        result['error']=type(exc).__name__+': '+str(exc)
    print(json.dumps(result,sort_keys=True))
    return 0 if result['status']=='PASS' else 1

if __name__=='__main__':sys.exit(main())
