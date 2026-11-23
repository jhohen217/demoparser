"""Pure exact-name wire inspection and explicitly unqualified time-domain arithmetic."""
import ast,math,re,struct
from tools import restore_probe as wire

WEAPON=('m_iWeaponGameplayAnimState','m_flWeaponGameplayAnimStateTimestamp','m_iState','m_nDeployTick','m_bInReload','m_nNextPrimaryAttackTick','m_flNextPrimaryAttackTickRatio','m_nNextSecondaryAttackTick','m_flNextSecondaryAttackTickRatio','m_hOwnerEntity','m_nSubclassID','m_iItemDefinitionIndex')
PAWN=('m_hActiveWeapon','m_hMyWeapons','m_hLastWeapon','m_flNextAttack','m_networkAnimTiming')
def require(v,m):
 if not v:raise ValueError(m)
def one(raw,n,w,default=None):
 a=[v for k,t,v,_ in wire.fields(raw)if(k,t)==(n,w)];require(len(a)<=1,'Unique actual protobuf scalar');return a[0]if a else default
def select_DATA(raw,leaves):
 require(type(raw)is bytes and 0<len(raw)<=2*1024**2,'Finite actual class-paths output');out={}
 for line in raw.decode('utf8','strict').splitlines():
  if not line.strip():continue
  name,text=line.split('\t',1)
  if name.rsplit('.',1)[-1]not in leaves:continue
  p=ast.literal_eval(text);require(type(p)is list and 1<=len(p)<=16 and all(type(x)is int and 0<=x<65536 for x in p),'Actual bounded queried field path')
  require(name not in out or out[name]==p,'No arbitrary desired-name path selection');out[name]=p
 require(len(out)<=64 and len({tuple(v)for v in out.values()})==len(out),'Unique desired actual paths')
 return out,[n for n in leaves if not any(k.rsplit('.',1)[-1]==n for k in out)]
def flattened_DATA(raw):
 require(type(raw)is bytes and 0<len(raw)<=64*1024**2,'Bounded whole DEM for exact sendtables')
 tables=[]
 for _,cmd,_,payload,_ in wire.frames(raw):
  if cmd&63!=4:continue
  d=bytes(wire.cramjam.snappy.decompress_raw(payload))if cmd&64 else payload;data=one(d,1,2);require(type(data)is bytes and len(data)<=8*1024**2,'Actual CDemoSendTables.data')
  size,at=wire.varint(data,0);require(0<size<=8*1024**2 and at+size<=len(data),'Bounded actual flattened serializer extent');tables.append(data[at:at+size])
 require(len(tables)==1,'One exact sendtables frame, no arbitrary schema selection');f=tables[0]
 symbols=[v.decode('utf8','strict')for n,w,v,_ in wire.fields(f)if(n,w)==(2,2)];serializers=[v for n,w,v,_ in wire.fields(f)if(n,w)==(1,2)];fields=[v for n,w,v,_ in wire.fields(f)if(n,w)==(3,2)]
 require(0<len(symbols)<=131072 and 0<len(serializers)<=16384 and 0<len(fields)<=131072 and all(len(x)<=4096 for x in symbols),'Finite exact schema tables')
 return dict(symbols=symbols,serializers=serializers,fields=fields)
def descriptor_DATA(flat,cls,path):
 def symbol(n):
  if n is None:return None
  require(type(n)is int and 0<=n<len(flat['symbols']),'Actual serializer symbol index');return flat['symbols'][n]
 def find(name,version=None):
  s=[r for r in flat['serializers']if symbol(one(r,1,0))==name and(version is None or one(r,2,0,0)==version)];require(len(s)==1,'One actual class/child serializer');return s[0]
 r=find(cls)
 for depth,index in enumerate(path):
  indices=[]
  for n,w,v,_ in wire.fields(r):
   if n!=3:continue
   if w==0:indices.append(v)
   elif w==2:
    at=0
    while at<len(v):k,at=wire.varint(v,at);indices.append(k)
   else:raise ValueError('Actual fields_index protobuf type')
  require(type(index)is int and 0<=index<len(indices),'Exact descriptor path index');k=indices[index];require(0<=k<len(flat['fields']),'Actual leaf descriptor index');f=flat['fields'][k]
  if depth+1<len(path):r=find(symbol(one(f,7,0)),one(f,8,0,0));continue
  require(not any(n==11 for n,w,v,z in wire.fields(f)),'No polymorphic scalar assumption')
  def bits(n):
   v=one(f,n,5);return None if v is None else v.hex().upper()
  return dict(type=symbol(one(f,1,0)),name=symbol(one(f,2,0)),bit_count=one(f,3,0),low_raw4=bits(4),high_raw4=bits(5),encode_flags=one(f,6,0),serializer=symbol(one(f,7,0)),version=one(f,8,0),send_node=symbol(one(f,9,0)),encoder=symbol(one(f,10,0)),callback=symbol(one(f,12,0)))
 raise ValueError('Nonempty actual descriptor path required')
def count_DATA(text):
 m=re.fullmatch(r'U32\(([0-9]+)\)',text);require(m is not None,'Observed vector count, no absent-to-zero');n=int(m[1]);require(n<=1024,'Original generic vector1024 bound');return n
def time_domain_proposal_DATA(seconds,source_NET,target_NET,source_interval,target_interval):
 require(type(seconds)in(int,float)and math.isfinite(seconds)and seconds>=0,'Observed finite source timestamp')
 require(all(type(x)is int and 0<=x<2**31 for x in(source_NET,target_NET)),'Two independent actual NET labels')
 require(all(type(x)in(int,float)and math.isfinite(x)and x>0 for x in(source_interval,target_interval)),'Actual positive ServerInfo intervals')
 # This arithmetic is useful evidence but is NOT a proved origin convention.
 proposed=seconds+target_NET*target_interval-source_NET*source_interval;require(math.isfinite(proposed)and proposed>=0,'No negative/overflow time proposal')
 return dict(value_f32=struct.unpack('<f',struct.pack('<f',proposed))[0],source_NET=source_NET,target_NET=target_NET,source_interval=source_interval,target_interval=target_interval,producer_clock_basis_proved=False,write_authority=False)
def transfer_admission_DATA(observations):
 # Current measured client setter derives these fields locally. Until a
 # defining wire/producer mapping is proved, this module cannot authorize writes.
 require(type(observations)is list and observations,'Actual observations required')
 return dict(authorized=False,reason='Current state/timestamp producer mapping remains unproved; inspect declared wire absence/presence and normal deploy/weapon-service inputs first.',state_constants_allowed=False,timestamp_direct_copy_allowed=False,render_enable_write_allowed=False)
