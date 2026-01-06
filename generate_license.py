#!/usr/bin/env python3

import argparse
import datetime
import pathlib
import json
from base64 import b64decode
from base64 import b64encode
from Crypto.Cipher import ChaCha20_Poly1305
from Crypto.Util.Padding import unpad
from Crypto.Random import get_random_bytes
from Crypto.Signature import eddsa
from Crypto.Hash import BLAKE2b
from Crypto.PublicKey import ECC
from Crypto import Random
import sys

def rsa_sign(json_in, priv_key: pathlib.Path | None):

  message = ''
  if ('Signature' in json_in) and ('Payload' in json_in):
    message = json.dumps(json_in['Payload'], separators=(',', ':'))
  else:
    message = json.dumps(json_in, separators=(',', ':'))

  key_file = priv_key if priv_key else pathlib.Path("/usr/bin/priv.key")
  # sign the modified JSON
  key = ECC.import_key(key_file.read_text())
  h = BLAKE2b.new(digest_bits=256)
  h.update(bytes(message, 'utf-8'))

  signature = b64encode(eddsa.new(key, mode='rfc8032').sign(h.digest())).decode('utf-8')

  # generate output JSON
  json_out={}
  json_out['Version'] = '1.0.0'
  json_out['Signature'] = signature
  if ('Signature' in json_in) and ('Payload' in json_in):
    json_out['Payload'] = json_in['Payload']
  else:
    json_out['Payload'] = json_in

  print(json.dumps(json_out, indent=4))

if __name__ == "__main__":

    # Specify input arguments
    args_parser = argparse.ArgumentParser(
        description="Generate a license content for Aware offline licensing"
    )
    args_parser.add_argument("--date", required=False, default=None, type=str,
            help="Specify the expirty date in the following format: yyyy-mm-dd (e.g. 2025-05-28)."
                 "\nIf not specified, unlimited license will be generated"
            )
    args_parser.add_argument("--boxes", nargs='+', required=True,
            help="The list of box IDs to generate the license file for (e.g. JPCP0033 JPCP0045)"
            )
    args_parser.add_argument("--priv", required=True)

    args = args_parser.parse_args()

    # Check argument correctness
    try:
        date = datetime.datetime.strptime(args.date, "%Y-%m-%d").date() if args.date is not None else None
    except:
        print ("ERROR: Incorrect date format. Expected: yyyy-mm-dd, specifed: ", args.date)
        exit (1)

    boxes = [box.upper() for box in args.boxes]
    joined_boxes = boxes[0] if len(boxes) == 1 else "(" + "|".join(boxes) + ")"
    serial = "0HAWK00" + joined_boxes + "........."

    # The first inital items
    template = json.loads('{"Version": "1.0.0", "OnlineAPIEnabled": false, "TelemetryEnabled": false, "Type": "Offline", "CameraSerial": []}')

    # Add expiration date if required
    if date is not None:
        date_template = json.loads('{"Year": 1, "Month": 1, "Day": 1}')
        date_template["Year"] = date.year
        date_template["Month"] = date.month
        date_template["Day"] = date.day
        template["ExpirationDate"] = date_template

    # Add camera serial numbers
    template["CameraSerial"].append(serial)

    # Last item
    template["LicenseKey"] = "not-applicable"

    # Create temporaty payload file to use for generation
    actual_payload = json.dumps(template, indent=4)
    rsa_sign(template, pathlib.Path(args.priv))
