import argparse
from pathlib import Path
import uvicorn
from app.public_gateway import create_gateway

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--registry',type=Path,required=True)
    parser.add_argument('--port',type=int,choices=(8099,8100),default=8099)
    args=parser.parse_args()
    uvicorn.run(create_gateway(args.registry),host='127.0.0.1',port=args.port,access_log=False)

if __name__=='__main__':main()
