"""Observe exact paused labels even when an adjacent seek emits no skip ACK."""
import re
import time
import uuid


def wait_exact_seek(send, read, destination, *, timeout=30, clock=time.monotonic, token_factory=None):
    if type(destination) is not int or destination < 0:
        raise ValueError('Nonnegative exact destination required')
    token_factory = (lambda:uuid.uuid4().hex) if token_factory is None else token_factory
    deadline, consecutive, observations = clock()+timeout, 0, []
    while clock() < deadline:
        token = 'EXACT_SEEK_'+token_factory()
        begin,end = token+'_BEGIN',token+'_END'
        send('echo '+begin,'demo_marktick','echo '+end)
        reply = ''
        while end not in reply and clock() < deadline:
            reply += read(.1)
            if len(reply) > 2*1024**2:
                raise ValueError('Unbounded exact-seek console reply')
        if reply.count(begin) != 1 or reply.count(end) != 1:
            raise ValueError('Incomplete or ambiguous exact-seek console fence')
        start,stop = reply.index(begin)+len(begin),reply.index(end)
        if stop < start:
            raise ValueError('Reversed exact-seek console fence')
        labels = re.findall(r'Marked tick (\d+) in',reply[start:stop])
        if len(labels) != 1:
            raise ValueError('One actual paused label per exact-seek fence required')
        label = int(labels[0])
        observations.append(dict(actual_paused_label=label,begin=begin,end=end,
            completion_acknowledged=f'finished at tick {destination}' in reply))
        consecutive = consecutive+1 if label == destination else 0
        if consecutive >= 2:
            return dict(destination=destination,consecutive_exact_readbacks=consecutive,
                        observations=observations,stable_paused_label=True,
                        completion_acknowledged=any(r['completion_acknowledged'] for r in observations))
    raise ValueError('Exact paused seek label did not stabilize: '+str(destination))
