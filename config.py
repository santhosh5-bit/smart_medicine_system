"""
config.py
Central settings for the Smart Medicine Stock and Shortage Prediction System.
Every other file imports its settings from here, so values are changed in one place.
"""

import os

# Folder that contains this file (the main project folder)
BASE_DIR = os.path.abspath(os.path.dirname(__file__))

# SQLite database location (inside the instance folder)
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
DATABASE_PATH = os.path.join(INSTANCE_DIR, "pharmacy.db")

# Flask settings
SECRET_KEY = "smart-medicine-secret-key-change-in-production"
DEBUG = True
HOST = "127.0.0.1"
PORT = 5000

# Pharmacy details (shown on printed bills)
PHARMACY_NAME = "MediCare Pharmacy"
PHARMACY_ADDRESS = "12, Anna Salai, Madurai, Tamil Nadu"
PHARMACY_PHONE = "+91 98765 43210"

# Inventory and forecasting defaults
DEFAULT_LEAD_TIME_DAYS = 5          # Days a supplier takes to deliver
DEFAULT_SERVICE_LEVEL_Z = 1.65      # Z-score for ~95% service level
DEFAULT_REVIEW_PERIOD_DAYS = 30     # Days of demand to cover when reordering
LOW_STOCK_THRESHOLD = 20            # Simple fixed-threshold alert level
MOVING_AVERAGE_WINDOW = 7           # Days used in moving average forecast
HISTORY_DAYS_FOR_FORECAST = 90      # Days of billing history to analyse

# Expiry monitoring windows (in days)
EXPIRY_WINDOWS = [30, 60, 90]

# Shortage risk score cut-offs (score is 0 to 100)
RISK_HIGH = 70
RISK_MEDIUM = 40

# Billing
GST_PERCENT = 0.0                   # Medicines kept at 0% for simplicity; change if needed