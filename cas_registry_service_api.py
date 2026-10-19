"""
Module for fetching chemical data from CAS Registry Service.

# Example request:
curl -X 'GET' \
  'https://commonchemistry.cas.org/direct-api/detail?cas_rn=50-00-0' \
  -H 'accept: application/json' \
  -H 'x-origin: https://commonchemistry.cas.org/api-overview' \
  -H 'X-API-KEY: ${CAS_REGISTRY_SERVICE_API_KEY}'

# API:
{
  "swagger": "2.0",
  "info": {
    "version": "2.0",
    "title": "Common Chemistry AWS Api Gateway"
  },
  "host": "commonchemistry.cas.org",
  "basePath": "/direct-api",
  "schemes": [
    "https"
  ],
  "securityDefinitions":{
    "ApiKeyAuth":{
      "type": "apiKey",
      "in": "header",
      "name": "X-API-KEY"
    }
  },
  "security":[
    {
      "ApiKeyAuth": []
    }
  ],
  "paths": {
    "/detail": {
      "get": {
        "description": "<b>Sample cURL:</b><br><code>curl -X GET 'https://commonchemistry.cas.org/direct-api/detail?cas_rn=50-00-0' -H 'X-API-KEY: your_api_key'</code>",
        "parameters": [
          {
            "name": "x-origin",
            "in": "header",
            "type": "string",
            "default": "https://commonchemistry.cas.org/api-overview",
            "x-hidden": true
          },
          {
            "name": "cas_rn",
            "in": "query",
            "type": "string"
          },
          {
            "name": "uri",
            "in": "query",
            "type": "string"
          }
        ],
        "responses": {
          "200": {
            "description": "Success",
            "schema": {
              "$ref": "#/definitions/DetailResultModel"
            }
          },
          "404": {
            "description": "Invalid Request"
          },
          "500": {
            "description": "Internal Server Error"
          }
        }
      }
    },
    "/export": {
      "description": "<b>Sample cURL:</b><br><code>curl -X GET 'https://commonchemistry.cas.org/direct-api/export?uri=substance%2Fpt%2F7732185' -H 'X-API-KEY: your_api_key'</code>",
      "get": {
        "parameters": [
          {
            "name": "x-origin",
            "in": "header",
            "type": "string",
            "default": "https://commonchemistry.cas.org/api-overview",
            "x-hidden": true
          },
          {
            "name": "uri",
            "in": "query",
            "type": "string"
          },
          {
            "name":"returnAsAttachment",
            "in": "query",
            "type": "boolean",
            "default": false
          }
        ],
        "produces": [
          "text/plain"
        ],
        "responses": {
          "200": {
            "description": "Success",
            "schema": {
              "example": "Water\nH2O\n7732-18-5 Copyright (C) 2021 ACS\n  1  0  0  0  0  0  0  0  0  0999 V2000\n    0.0000    0.0000    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0\nM  END"
            }
          },
          "404": {
            "description": "Invalid Request"
          },
          "500": {
            "description": "Internal Server Error"
          }
        }
      }
    },
    "/search": {
      "description": "<b>Sample cURL:</b><br><code>curl -X GET 'https://commonchemistry.cas.org/direct-api/search?q=formaldehyde' -H 'X-API-KEY: your_api_key'</code>",
      "get": {
        "parameters": [
          {
            "name": "x-origin",
            "in": "header",
            "type": "string",
            "default": "https://commonchemistry.cas.org/api-overview",
            "x-hidden": true
          },
          {
            "name": "q",
            "in": "query",
            "type": "string"
          },
          {
            "name": "offset",
            "in": "query",
            "type": "string"
          },
          {
            "name": "size",
            "in": "query",
            "type": "string"
          }
        ],
        "responses": {
          "200": {
            "description": "Success",
            "schema": {
              "$ref": "#/definitions/SearchResponseModel"
            }
          },
          "400": {
            "description": "Invalid Request"
          },
          "500": {
            "description": "Internal Server Error"
          }
        }
      }
    }
  },
  "definitions": {
    "SearchResponseModel": {
      "type": "object",
      "properties": {
        "count": {
          "type": "string",
          "example": 1
        },
        "results": {
          "example": [
            {
              "rn": "50-00-0",
              "name": "Formaldehyde",
              "image": "<svg xmlns=\"http://www.w3.org/2000/svg\" color-interpolation=\"auto\" color-rendering=\"auto\" fill=\"black\" fill-opacity=\"1\" font-family=\"'Dialog'\" font-size=\"12\" font-style=\"normal\" font-weight=\"normal\" height=\"23.28\" image-rendering=\"auto\" shape-rendering=\"auto\" stroke=\"black\" stroke-dasharray=\"none\" stroke-dashoffset=\"0\" stroke-linecap=\"square\" stroke-linejoin=\"miter\" stroke-miterlimit=\"10\" stroke-opacity=\"1\" stroke-width=\"1\" text-rendering=\"auto\" viewBox=\"0 0 2578 776\" width=\"77.34\"> <!--Generated by the Batik Graphics2D SVG Generator--> <g> <g fill=\"white\" stroke=\"white\"> <rect height=\"776\" stroke=\"none\" width=\"2578\" x=\"0\" y=\"0\" /> </g> <g stroke-linecap=\"round\" stroke-linejoin=\"round\" stroke-width=\"44\" text-rendering=\"geometricPrecision\" transform=\"translate(32866,32758)\"> <line fill=\"none\" x1=\"-31812\" x2=\"-30763\" y1=\"-32494\" y2=\"-32494\" /> <line fill=\"none\" x1=\"-31812\" x2=\"-30763\" y1=\"-32352\" y2=\"-32352\" /> <text font-family=\"sans-serif\" font-size=\"433.3333\" stroke=\"none\" x=\"-32762\" xml:space=\"preserve\" y=\"-32242\">CH</text> <text font-family=\"sans-serif\" font-size=\"313.3333\" stroke=\"none\" x=\"-32185\" xml:space=\"preserve\" y=\"-32153\">2</text> <text font-family=\"sans-serif\" font-size=\"433.3333\" stroke=\"none\" x=\"-30729\" xml:space=\"preserve\" y=\"-32242\">O</text> </g> </g> </svg>"
            }
          ]
        }
      },
      "title": "SearchResponseModel"
    },
    "DetailResultModel": {
      "type": "object",
      "properties": {
        "uri": {
          "type": "string",
          "example": "substance/pt/50000"
        },
        "rn": {
          "type": "string",
          "example": "50-00-0"
        },
        "name": {
          "type": "string",
          "example": "Formaldehyde"
        },
        "image": {
          "type": "string",
          "example": "<svg xmlns=\"http://www.w3.org/2000/svg\" color-interpolation=\"auto\" color-rendering=\"auto\" fill=\"black\" fill-opacity=\"1\" font-family=\"'Dialog'\" font-size=\"12\" font-style=\"normal\" font-weight=\"normal\" height=\"23.28\" image-rendering=\"auto\" shape-rendering=\"auto\" stroke=\"black\" stroke-dasharray=\"none\" stroke-dashoffset=\"0\" stroke-linecap=\"square\" stroke-linejoin=\"miter\" stroke-miterlimit=\"10\" stroke-opacity=\"1\" stroke-width=\"1\" text-rendering=\"auto\" viewBox=\"0 0 2578 776\" width=\"77.34\"> <!--Generated by the Batik Graphics2D SVG Generator--> <g> <g fill=\"white\" stroke=\"white\"> <rect height=\"776\" stroke=\"none\" width=\"2578\" x=\"0\" y=\"0\" /> </g> <g stroke-linecap=\"round\" stroke-linejoin=\"round\" stroke-width=\"44\" text-rendering=\"geometricPrecision\" transform=\"translate(32866,32758)\"> <line fill=\"none\" x1=\"-31812\" x2=\"-30763\" y1=\"-32494\" y2=\"-32494\" /> <line fill=\"none\" x1=\"-31812\" x2=\"-30763\" y1=\"-32352\" y2=\"-32352\" /> <text font-family=\"sans-serif\" font-size=\"433.3333\" stroke=\"none\" x=\"-32762\" xml:space=\"preserve\" y=\"-32242\">CH</text> <text font-family=\"sans-serif\" font-size=\"313.3333\" stroke=\"none\" x=\"-32185\" xml:space=\"preserve\" y=\"-32153\">2</text> <text font-family=\"sans-serif\" font-size=\"433.3333\" stroke=\"none\" x=\"-30729\" xml:space=\"preserve\" y=\"-32242\">O</text> </g> </g> </svg>"
        },
        "inchi": {
          "type": "string",
          "example": "InChI=1S/CH2O/c1-2/h1H2"
        },
        "inchiKey": {
          "type": "string",
          "example": "WSFSSNUMVMOOMR-UHFFFAOYSA-N"
        },
        "smile": {
          "type": "string",
          "example": "C=O"
        },
        "canonicalSmile": {
          "type": "string",
          "example": "C=O"
        },
        "molecularFormula": {
          "type": "string",
          "example": "CH2O"
        },
        "molecularMass": {
          "type": "string",
          "example": 30.03
        },
        "experimentalProperties": {
          "example": [
            {
              "name": "Boiling Point",
              "property": "-19.5 °C",
              "sourceNumber": 1
            },
            {
              "name": "Melting Point",
              "property": "-92 °C",
              "sourceNumber": 1
            },
            {
              "name": "Density",
              "property": "0.8 g/cm3",
              "sourceNumber": 1
            }
          ]
        },
        "propertyCitations": {
          "example": [
            {
              "docUri": "",
              "sourceNumber": 1,
              "source": "Hazardous Substances Data Bank data were obtained from the National Library of Medicine (US)"
            }
          ]
        },
        "synonyms": {
          "example": [
            "Formaldehyde","BFV","Fannoform","Formalin","Formalith","Formic aldehyde","Formol","Fyde","Methanal","Methyl aldehyde","Methylene oxide","Oxomethane","Oxymethylene","Superlysoform","Lysoform","Morbicid","Paraform","Methaldehyde","Floguard 1015","FM 282","F-gen","Fordor","NSC 298885","Formalin LM","Optilyse","Formalin Taisei","Formaldehyde-12C","FS 850A"
          ]
        },
        "replacedRns": {
          "example": [
            "8005-38-7","8006-07-3","8013-13-6","112068-71-0","1053659-79-2","1156543-56-4","1158237-02-5","1227476-28-9","1357848-44-2","1416946-65-0","1609158-91-9","2100305-91-5"
          ]
        }
      },
      "title": "DetailResponseModel"
    }
  }
}
"""

import os
from dotenv import find_dotenv, load_dotenv

# Loads API key from .env file into environment variables
load_dotenv(find_dotenv(usecwd=True))

CAS_REGISTRY_SERVICE_API_KEY = os.getenv("CAS_REGISTRY_SERVICE_API_KEY")

import json
import random
import threading
import time
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from tqdm import tqdm

DETAIL_URL = "https://commonchemistry.cas.org/direct-api/detail"
X_ORIGIN = "https://commonchemistry.cas.org/api-overview"
RETRY_STATUS = {429, 500, 502, 503, 504}

session = requests.Session()


class CasRegistryCache:
    """Append-only JSONL cache of every CAS Registry response (full JSON body).

    One line per CAS: {"cas", "status_code", "fetched_at", "response"}. Successful (200)
    and not-found (404) lookups are cached; rate-limit/server/network errors are not,
    so they are retried on the next run. Later lines override earlier ones on load.
    """

    CACHEABLE_STATUS = {200, 404}

    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        self._entries = {}
        if os.path.exists(path):
            with open(path) as f:
                for line in f:
                    if line.strip():
                        entry = json.loads(line)
                        self._entries[entry["cas"]] = entry

    def __len__(self):
        return len(self._entries)

    def get(self, cas):
        return self._entries.get(cas)

    def put(self, cas, status_code, response):
        if status_code not in self.CACHEABLE_STATUS:
            return
        entry = {
            "cas": cas,
            "status_code": status_code,
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "response": response,
        }
        with self._lock:
            self._entries[cas] = entry
            with open(self.path, "a") as f:
                f.write(json.dumps(entry) + "\n")


def _smiles_from_response(data):
    if not data:
        return None
    return (data.get("canonicalSmile") or data.get("smile") or "").strip() or None


def cas_to_smiles_cas_registry(
    cas, api_key=CAS_REGISTRY_SERVICE_API_KEY, debug=False, max_retries=3, cache=None
):
    """Fetch SMILES for a CAS RN from the CAS Common Chemistry API.

    Returns (cas, smiles, status_code). smiles is None if not found; status_code is
    None if no response was received. If a CasRegistryCache is given, it is consulted
    first and every cacheable response is stored with its full JSON body.
    """
    if cache is not None and (hit := cache.get(cas)) is not None:
        return cas, _smiles_from_response(hit["response"]), hit["status_code"]
    if not api_key:
        raise ValueError(
            "CAS_REGISTRY_SERVICE_API_KEY is not set. Add it to .env (see .env.example)."
        )
    headers = {
        "accept": "application/json",
        "x-origin": X_ORIGIN,
        "X-API-KEY": api_key,
    }
    status = None
    for attempt in range(max_retries):
        time.sleep(random.uniform(0.2, 0.5))  # Avoid hitting rate limits
        try:
            response = session.get(
                DETAIL_URL, params={"cas_rn": cas}, headers=headers, timeout=10
            )
        except requests.exceptions.RequestException as e:
            if debug:
                print(f"[CAS Registry] Error fetching cas {cas}: {e}")
            continue
        status = response.status_code
        if status in RETRY_STATUS:
            time.sleep(2**attempt)
            continue
        if status != 200:
            if debug:
                print(f"[CAS Registry] cas {cas}: HTTP {status}")
            if cache is not None:
                cache.put(cas, status, None)
            return cas, None, status
        data = response.json()
        if cache is not None:
            cache.put(cas, status, data)
        return cas, _smiles_from_response(data), status
    return cas, None, status


def fetch_smiles_from_cas_cas_registry_parallel(
    cas_list, debug=False, max_workers=1, cache=None
):
    """Fetch SMILES in parallel using ThreadPoolExecutor."""
    results = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_cas = {
            executor.submit(cas_to_smiles_cas_registry, cas, debug=debug, cache=cache): cas
            for cas in cas_list
        }
        for future in tqdm(
            as_completed(future_to_cas), total=len(cas_list), desc="Fetching SMILES"
        ):
            results.append(future.result())
    return results


def test():
    cache = CasRegistryCache("cas_registry_cache_test.jsonl")
    for cas in ["50-00-0", "64-17-5", "71-43-2", "0-00-0"]:
        print(cas_to_smiles_cas_registry(cas, debug=True, cache=cache))


if __name__ == "__main__":
    test()
