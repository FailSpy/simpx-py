import hashlib
import logging
import os
import re
import shutil
import subprocess
import stat
import socket
import time


from enum import Enum
from string import Template
from pathlib import Path


import requests
from tqdm.auto import tqdm
from requests.exceptions import ConnectionError, Timeout



# Configure logging
logging.basicConfig(format="[%(levelname)s] %(message)s",level=logging.DEBUG)
logger = logging.getLogger(__name__)


# Contants
APP_NAME:str = "simplex-chat"
DIR_NAME:str = "simplex-dir"
download_dir:str = os.path.join(Path.home(),DIR_NAME)
abs_file_path:str = os.path.join(download_dir,APP_NAME)
# 
try:
    os.mkdir(download_dir)
except FileExistsError:
    pass



class OS(Enum):
    LINUX = "ubuntu-22_04-x86_64"
    MACOS = "macos-x86-64"
    WINDOWS = "windows-x86-64"



class SimpleXDaemon:
    """Automatic download of simplex client from the offical simplex github page

    The download will be saved to the simplex-dir folder in the /home/[user] directory if the client is already download
    it will be run in the background.
    """
    
    def __init__(self):
        self.base_url = Template("https://github.com/simplex-chat/simplex-chat/releases/latest/download/simplex-chat-${os}")
        # Link used to check hashes
        self.release_url = "https://github.com/simplex-chat/simplex-chat/releases"
        self.operating_system = os.uname().sysname
        self.set_platform()

    # The OS will default to linux version 
    def set_platform(self):
        if self.operating_system == "Windows":
            self.operating_system = OS.WINDOWS.value
            APP_NAME = APP_NAME+".exe"
        elif self.operating_system == "Darwin":
            self.operating_system = OS.MACOS.value
        else:
            self.operating_system = OS.LINUX.value

        
    def download(self):
        logging.info(f"Download Started")
        try:
            response = requests.get(url=self.base_url.safe_substitute(os=self.operating_system), stream=True)
            total_size = int(response.headers.get('content-length', 0))
            with open(abs_file_path, 'wb') as file, tqdm(
                desc=f"Downloading SimpleX for \033[5m {self.operating_system} \033[0m",
                total=total_size,
                unit='iB',
                unit_scale=True
            )as progress_bar:
                    for data in response.iter_content(chunk_size=1024):
                        size = file.write(data)
                        progress_bar.update(size)
                
            
            # Until simplex hash file contains all the hashes need to verify the install this will be the default method
            with open(abs_file_path,"rb") as file:
                digest = hashlib.file_digest(file, "sha256").hexdigest()
            logging.info(f"SimpleX file hash: \033[1m {digest} \033[0m")
            logging.info(f"Check file hash here: {self.release_url}")

            # Scrape release page to verify hash
            response = requests.get(self.release_url).text
            if re.search(digest, response):
                logging.info("Download Successful!")
            else:
                logging.warning("Integrity Check Failed. Retrying.")
                self.download()

            
           # while True:
           #     file_integrity_check = input("Is the hash correct?[Y/n] ")
           #     if file_integrity_check.lower() in ['', 'y', "yes"]:
           #         os.chmod(abs_file_path, 0o755)
           #         logging.info(f"Download Successful!")
           #          Simplex needs to be run so that there is an initial user
           #          proccess dies after 50 secs
           #          subprocess.run([abs_file_path])
           #         break
           #     elif file_integrity_check.lower() in ['n',"no"]:
           #         logging.info("Retrying download!")
           #         self.download()
           #         break
           #     else:
           #         logging.warning("Input not recognized.")
           #       continue
                
        except ConnectionError:
            logging.critical(f"Connection Failed! Are you connected to the internet?")
            
        except Timeout:
            logging.critical(f"Connection timed out.")
            shutil.rmtree(download_dir)
            
        except KeyboardInterrupt:
            logging.info("Exiting")
            
        except Exception as e:
            logging.critical(f"Download Failed!\nError: {e}")
            shutil.rmtree(download_dir)
            


    def run(self, port_number=5225, timeout=15):
        try:
            if APP_NAME not in os.listdir(download_dir):
                self.download()

            exe_path = Path(abs_file_path)
            mode = exe_path.stat().st_mode
            if not (mode & stat.S_IXUSR):
                exe_path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

            bg_task = subprocess.Popen(
                [
                    str(exe_path),
                    "--chat-server-port", str(port_number),
                    "--mute",
                    "--create-bot-display-name", "initial_name",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

            # Wait until the port is actually open or timeout
            start = time.time()
            while True:
                if bg_task.poll() is not None:
                    raise RuntimeError("SimpleX daemon exited prematurely")

                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.settimeout(0.1)
                    if s.connect_ex(("127.0.0.1", port_number)) == 0:
                        logging.info(f"SimpleX daemon listening on port {port_number}")
                        return  # success

                if time.time() - start > timeout:
                    bg_task.kill()
                    raise TimeoutError(
                        f"SimpleX daemon did not bind to port {port_number} within {timeout}s"
                    )
                time.sleep(0.5)

        except KeyboardInterrupt:
            logging.info("Exiting")
            bg_task.kill()
        except UnboundLocalError:
            logging.warning("Background Task not running so not killed.")
        except PermissionError:
            logging.critical("Premission denied while try to access executable.")
            shutil.rmtree(abs_file_path)
        except Exception as e:
            logging.critical("Running simplex in the background failed")
            bg_task.kill()
