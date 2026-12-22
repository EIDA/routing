#!/usr/bin/python3

"""Retrieve data from a Routing WS (or Arclink server) to be used locally

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
any later version.

   :Copyright:
       2014-2025 GFZ Helmholtz Centre for Geosciences, Potsdam, Germany
   :License:
       GPLv3
   :Platform:
       Linux

.. moduleauthor:: Javier Quinteros <javier@gfz.de>, GEOFON, GFZ Potsdam
"""

import os
import shutil
import argparse
import logging
import pickle
import json
import datetime
from pprint import pprint
from urllib.parse import urlparse
from routing.utils import addremote
from routing.utils import addroutes
from routing.utils import addvirtualnets
from routing.utils import cachestations
from routing.utils import FDSNRules
from routing.utils import RequestMerge
from routing.utils import replacelast
from routing.routing import Config


def mergeRoutes(fileroutes: str, synchrolist: str, allowOverlaps: bool = False):
    """Retrieve routes from different sources and merge them with the local
ones in the routing tables. The configuration file is checked to see whether
overlapping routes are allowed or not. A pickled version of the routing
table is saved under the same filename plus ``.bin`` (e.g. routing.xml.bin).

:param fileroutes: File containing the local routing table. Based on this name the JSON file containing the data centre information is derived.
:type fileroutes: str
:param synchrolist: List of data centres where routes should be imported from
:type synchrolist: str
:param allowOverlaps: Specify if overlapping streams should be allowed or not
:type allowOverlaps: bool

"""

    logs = logging.getLogger('mergeRoutes')
    logs.info('Synchronizing with: %s' % synchrolist)

    ptRT = addroutes(fileroutes, allowOverlaps=allowOverlaps)
    ptVN = addvirtualnets(fileroutes)
    eidaDCs = list()
    eidaDCs.append(json.load(open(replacelast(fileroutes, '.xml', '.json'))))

    for line in synchrolist.splitlines():
        if not len(line):
            break
        logs.debug(str(line.split(',')))
        dcid, url = line.split(',')
        url = url.strip()
        parts = urlparse(url)

        if parts.scheme in ('file', ''):
            if parts.path != 'routing-%s.xml' % dcid:
                msg = 'Routes from %s must be in a file called "routing-%s.xml' \
                      % (dcid, dcid)
                logs.error(msg)
                raise Exception('File must be called "routing-%s.xml"' % dcid)
        else:
            try:
                addremote(os.path.expanduser('~/routing/data/routing-%s.xml' % dcid.strip()), url.strip())
                addremote(os.path.expanduser('~/routing/data/routing-%s.json' % dcid.strip()), url.strip(), method='dc')
            except Exception:
                msg = 'Failure updating routing information from %s (%s)' % \
                      (dcid, url)
                logs.error(msg)

        if os.path.exists(os.path.expanduser('~/routing/data/routing-%s.xml' % dcid.strip())):
            # FIXME addroutes should return no Exception ever and skip a
            # problematic file returning a coherent version of the routes
            print('Adding REMOTE %s' % dcid)
            ptRT = addroutes(os.path.expanduser('~/routing/data/routing-%s.xml' % dcid.strip()),
                             routingtable=ptRT, allowOverlaps=allowOverlaps)
            ptVN = addvirtualnets(os.path.expanduser('~/routing/data/routing-%s.xml' % dcid.strip()),
                                  vnTable=ptVN)
            try:
                # Do a dryrun first to validate tha tall modifications can be done
                addroutes(os.path.expanduser('~/routing/data/routing-%s.xml' % dcid.strip()), dryrun=True,
                          routingtable=ptRT, allowOverlaps=allowOverlaps)
                addvirtualnets(os.path.expanduser('~/routing/data/routing-%s.xml' % dcid.strip()), dryrun=True,
                               vnTable=ptVN)
                # Do the real update
                ptRT = addroutes(os.path.expanduser('~/routing/data/routing-%s.xml' % dcid.strip()),
                                 routingtable=ptRT, allowOverlaps=allowOverlaps)
                ptVN = addvirtualnets(os.path.expanduser('~/routing/data/routing-%s.xml' % dcid.strip()),
                                      vnTable=ptVN)
            except Exception:
                msg = 'Failure updating routing information from %s. Recovering from backup.' % (dcid,)
                logs.error(msg)
                shutil.copy(os.path.expanduser('~/routing/data/routing-%s.xml.bck' % dcid.strip()), os.path.expanduser('~/routing/data/routing-%s.xml' % dcid.strip()))
                # Do the real update
                ptRT = addroutes(os.path.expanduser('~/routing/data/routing-%s.xml' % dcid.strip()),
                                 routingtable=ptRT, allowOverlaps=allowOverlaps)
                ptVN = addvirtualnets(os.path.expanduser('~/routing/data/routing-%s.xml' % dcid.strip()),
                                      vnTable=ptVN)

        if os.path.exists(os.path.expanduser('~/routing/data/routing-%s.json' % dcid.strip())):
            print('Adding REMOTE data center information from %s' % dcid)
            eidaDCs.append(json.load(open(os.path.expanduser('~/routing/data/routing-%s.json' % dcid.strip()))))

    try:
        os.remove(os.path.expanduser('~/routing/data/%s.bin' % fileroutes))
    except Exception:
        pass

    # Check that the FDSNRules object can be created
    rm = RequestMerge()
    for st, routes in ptRT.items():
        for ro in routes:
            # For each dataset we export details only about the four basic services
            # The other services are informed in the main part of the JSON representation (not in the datasets)
            if ro.service not in ('dataselect', 'station', 'wfcatalog', 'availability'):
                continue
            rm.append(ro.service, ro.address, ro.priority, st, ro.tw)

    # result = self.getRoute(Stream('*', '*', '*', '*'), TW(None, None),
    #                        service='dataselect,wfcatalog,station,availability', alternative=True)
    fdsnresult = FDSNRules(rm, eidaDCs)
    json.dumps(fdsnresult, default=datetime.datetime.isoformat)

    for dc in fdsnresult['datacenters']:
        for repo in dc['repositories']:
            if 'datasets' in repo:
                logs.info('%s %s: %d datasets' % (dc['name'], repo['name'], len(repo['datasets'])))

    stationTable = dict()
    cachestations(ptRT, stationTable)

    result = dict()
    for dc in stationTable:
        for st in stationTable[dc]:
            try:
                result[dc] += len(stationTable[dc][st])
            except KeyError:
                result[dc] = len(stationTable[dc][st])
    pprint(result)

    # If in DEBUG logging level
    if logs.getEffectiveLevel() <= logging.DEBUG:
        # pprint(ptRT)
        pprint(ptVN)
        pprint(eidaDCs)

    with open('./%s.bin' % fileroutes, 'wb') as finalRoutes:
        pickle.dump((ptRT, stationTable, ptVN, eidaDCs), finalRoutes)
        logs.info('Routes in main Routing Table: %s\n' % len(ptRT))
        logs.info('Stations cached: %s\n' %
                  sum([len(stationTable[dc][st]) for dc in stationTable
                       for st in stationTable[dc]]))
        logs.info('Virtual Networks defined: %s\n' % len(ptVN))
        logs.info('Information from data centers: %s\n' % len(eidaDCs))


def main():
    # Check verbosity in the output
    msg = 'Get EIDA routing configuration and export it to the FDSN-WS style.'
    parser = argparse.ArgumentParser(description=msg)
    parser.add_argument('-l', '--loglevel',
                        help='Verbosity in the output.',
                        choices=['CRITICAL', 'ERROR', 'WARNING', 'INFO',
                                 'DEBUG'])
    args = parser.parse_args()

    config = Config()
    # Command line parameter has priority
    try:
        verbo = getattr(logging, args.loglevel)
    except Exception:
        # If no command-line parameter then read from config file
        try:
            verbo = config['verbosity']
            verbo = getattr(logging, verbo)
        except Exception:
            # Otherwise, default value
            verbo = logging.INFO

    # INFO is the default value
    logging.basicConfig(level=verbo)
    logs = logging.getLogger('getEIDAconfig')
    logs.setLevel(verbo)

    try:
        os.remove('./data/routing-tmp.xml.bin')
    except Exception:
        pass

    mergeRoutes(os.path.expanduser('./data/routing.xml'), config['synchronize'])


if __name__ == '__main__':
    main()
