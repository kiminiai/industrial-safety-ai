import argparse
from pathlib import Path
import uvicorn
from app.public_gateway import create_gateway

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--registry',type=Path,required=True)
    args=parser.parse_args()
    uvicorn.run(create_gateway(args.registry),host='127.0.0.1',port=8099,access_log=False)

if __name__=='__main__':main()
