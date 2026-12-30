import cv2
import ultralytics
import numpy
import pandas
import streamlit

print("OpenCV:", cv2.__version__)
print("Ultralytics:", ultralytics.__version__)
print("NumPy:", numpy.__version__)
print("Pandas:", pandas.__version__)
print("Streamlit:", streamlit.__version__)

import config
print("Base dir:", config.BASE_DIR)
print("Setup OK")