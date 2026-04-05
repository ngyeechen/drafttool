import pandas as pd
import time
from sqlalchemy import create_engine
import urllib
from geopy.geocoders import Nominatim
from geopy.extra.rate_limiter import RateLimiter
import os

# ==========================
# CONFIG
# ==========================
POP_CSV = "people per square kilometre.csv" #Lower tier local authorities from ONS
OUTPUT_EXCEL = "transactions_with_population_density_nominatim.xlsx"
CACHE_FILE = "latlon_to_la_cache.csv"

# SQL connection
server = "spotlesssqlserver.database.windows.net"
database = "spotless_production"
username = "SpotlessReader"
password = "@Reader-12345="

# ==========================
# STEP 1: SQL DATA
# ==========================
params = urllib.parse.quote_plus(
    f"DRIVER={{ODBC Driver 18 for SQL Server}};"
    f"SERVER={server};DATABASE={database};UID={username};PWD={password};"
)
engine = create_engine(f"mssql+pyodbc:///?odbc_connect={params}")

query = """
select a.*, b.machinename, c.[Name] as kioskname, c.Postcode,
       c.Lat as kiosklat, c.lon as kiosklon
from spotless_production.dbo.TransactionEntities a
LEFT JOIN spotless_production.dbo.KioskEntities b
   ON b.Id = a.KioskEntityId
LEFT JOIN spotless_production.dbo.LocationEntities c
   on c.Id = b.LocationEntityId and c.IsDeleted =0
where cast(a.transactiondate at time zone 'UTC' at time zone 'GMT Standard Time' as date) >= '2025-01-01'
and cast(a.transactiondate at time zone 'UTC' at time zone 'GMT Standard Time' as date) < dateadd(day,1,'2026-01-01')
and a.IsDeleted=0 and a.Test=0
and a.transactiontype in (4,6)
and a.tenantId <> 19068
"""
print("Fetching SQL data...")
sql_df = pd.read_sql(query, engine)
print(f"Rows: {len(sql_df)}")

# ==========================
# STEP 2: UNIQUE LOCATIONS
# ==========================
unique_locations = sql_df[['kiosklat','kiosklon']].drop_duplicates().reset_index(drop=True)
print(f"Unique locations: {len(unique_locations)}")

# ==========================
# STEP 3: LOAD CACHE (if exists)
# ==========================
if os.path.exists(CACHE_FILE):
    cache_df = pd.read_csv(CACHE_FILE)
    print(f"Loaded cache: {len(cache_df)} rows")
else:
    cache_df = pd.DataFrame(columns=['kiosklat','kiosklon','LocalAuthorityName'])

# Merge cache to avoid re-calling API
unique_locations = unique_locations.merge(
    cache_df,
    on=['kiosklat','kiosklon'],
    how='left'
)

# ==========================
# STEP 4: NOMINATIM SETUP
# ==========================
geolocator = Nominatim(user_agent="uk_population_density")
geocode = RateLimiter(geolocator.reverse, min_delay_seconds=1)

def get_local_authority(lat, lon):
    try:
        location = geocode((lat, lon), exactly_one=True, addressdetails=True)
        if location and 'address' in location.raw:
            addr = location.raw['address']
            return addr.get('county') or addr.get('municipality')
    except:
        return None

# ==========================
# STEP 5: GEOCODE ONLY MISSING
# ==========================
print("Starting geocoding...")

for i, row in unique_locations.iterrows():
    if pd.isna(row['LocalAuthorityName']):
        la = get_local_authority(row['kiosklat'], row['kiosklon'])
        unique_locations.at[i, 'LocalAuthorityName'] = la

        # Save progress every 10 rows
        if i % 10 == 0:
            unique_locations.to_csv(CACHE_FILE, index=False)
            print(f"Saved progress at row {i}")

# Final save
unique_locations.to_csv(CACHE_FILE, index=False)
print("Geocoding complete.")

# ==========================
# STEP 6: MERGE BACK
# ==========================
sql_df = sql_df.merge(unique_locations, on=['kiosklat','kiosklon'], how='left')

# ==========================
# STEP 7: MERGE POPULATION
# ==========================
pop_df = pd.read_csv(POP_CSV)

merged_df = sql_df.merge(
    pop_df,
    left_on='LocalAuthorityName',
    right_on='Lower Tier Local Authorities',
    how='left'
)

# ==========================
# STEP 8: EXPORT
# ==========================
merged_df.to_excel(OUTPUT_EXCEL, index=False)
print("DONE ✅")