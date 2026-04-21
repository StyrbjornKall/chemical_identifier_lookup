#!/bin/bash
# Define paths to files
source .env

# Get CIDs and SMILES from Pubchem
uv run $HOME/src/CAS_to_SMILES/get_smiles.py \
    --file=$OUTPUT_CAS_LIST_STEP2 \
    --out=$OUTPUT_CAS_SMILES_MAPPING_STEP2 \
    --database_out=$DATABASE \
    --cas_cid_file=$PUBCHEM_CAS_CID_MAPPING \
    --cid_smiles_file=$PUBCHEM_CID_SMILES_MAPPING \
    --candl_smiles_file=$CANDL_CAS_SMILES_MAPPING \
    --reach_smiles_file=$REACH_CAS_SMILES_MAPPING \
    --use-cached 
    #--query-cactus-api \
    #--use-cirpy 