# SPDX-License-Identifier: GPL-3.0-or-later
"""A stand-in SoapySDR with one transmit-capable device, for tests. It is not a radio: writeStream counts what it is
handed and waits as long as a radio at that sample rate would take to send it."""
import sys
import time
import types

seen = {'opened': 0, 'closed': 0, 'writes': 0, 'samples': 0, 'nan_writes': 0}


def install(rate=1e6):
    for k in seen:
        seen[k] = 0

    class Device:
        def __init__(self, kw):
            seen['opened'] += 1

        def getNumChannels(self, direction):
            return 1

        def setSampleRate(self, *a):
            pass

        def setFrequency(self, *a):
            pass

        def setGain(self, *a):
            pass

        def setupStream(self, *a):
            return object()

        def activateStream(self, st):
            pass

        def deactivateStream(self, st):
            pass

        def closeStream(self, st):
            seen['closed'] += 1

        def writeStream(self, st, bufs, n, timeoutUs=0):
            import numpy as np
            seen['writes'] += 1
            seen['samples'] += n
            seen['nan_writes'] += int(np.isnan(np.asarray(bufs[0])).any())
            time.sleep(n / float(rate))
            return types.SimpleNamespace(ret=n)

        @staticmethod
        def enumerate():
            return [{'driver': 'fake', 'label': 'stand-in TX radio'}]

    mod = types.ModuleType('SoapySDR')
    mod.Device, mod.SOAPY_SDR_TX, mod.SOAPY_SDR_CF32 = Device, 1, 'CF32'
    sys.modules['SoapySDR'] = mod
    return seen
