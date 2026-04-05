#for geojson - detailing+cleaning
import pandas as pd
import rasterio
from rasterio.warp import transform
from sqlalchemy import create_engine
import urllib
import json
from geopy.distance import geodesic

# -------------------------
# CONFIGURATION
# -------------------------
#POP_RASTER = r"C:\Users\Yee Chen\OneDrive - Spotless Water\orientation\stationprofilling\uk_residential_population_2021.tif"  # TIFF from Carnell et al.
POP_RASTER = "uk_residential_population_2021.tif"  # TIFF from Carnell et al.
OUTPUT_EXCEL = "transactions_popdensity_clean+detail.xlsx"


# SQL Server connection
server = "spotlesssqlserver.database.windows.net"
database = "spotless_production"
username = "SpotlessReader"
password = "@Reader-12345="

# -------------------------
# STEP 1: Pull SQL Data
# -------------------------
params = urllib.parse.quote_plus(
    f"DRIVER={{ODBC Driver 18 for SQL Server}};"
    f"SERVER={server};DATABASE={database};UID={username};PWD={password};"
)
engine = create_engine(f"mssql+pyodbc:///?odbc_connect={params}")

query = """

SELECT x.*, 
    CASE WHEN kioskdeletiontime is null AND [NearbyKiosks_3km] is not null THEN [NearbyKioskCount_3km] END as 'NearbyKioskCount2_3km',
    CASE WHEN kioskdeletiontime is null AND [NearbyKiosks_1km] is not null THEN [NearbyKioskCount_1km] END as 'NearbyKioskCount2_1km'
FROM (
    SELECT 
        a.*, 
        b.machinename, 
        c.[Name] as 'kioskname', 
        c.Postcode, 
        c.Lat as 'kiosklat', 
        c.lon as 'kiosklon', 
        CASE c.IsDeleted WHEN 1 THEN c.DeletionTime ELSE NULL END as 'kioskdeletiontime',
        DATEPART(month, CAST(a.transactiondate AT TIME ZONE 'UTC' AT TIME ZONE 'GMT Standard Time' AS date)) AS 'TransactionMonth',
    
        -- Nearby kiosks within 3 km
        STUFF((
            SELECT ', ' + nearby.[Name]
            FROM spotless_production.dbo.LocationEntities nearby
            WHERE nearby.Id <> c.Id 
              AND nearby.IsDeleted = 0
              AND nearby.[Name] <> 'Spotless Test Location'
              AND (geography::Point(c.Lat, c.lon, 4326)
                   .STDistance(geography::Point(nearby.Lat, nearby.lon, 4326))) <= 3000
            FOR XML PATH('')
            ), 1, 2, '') AS 'NearbyKiosks_3km',

        -- Count of kiosks within 3 km
        (
            SELECT COUNT(DISTINCT nearby.Id)
            FROM spotless_production.dbo.LocationEntities nearby
            WHERE nearby.Id <> c.Id 
              AND nearby.IsDeleted = 0
              AND nearby.[Name] <> 'Spotless Test Location'
              AND (geography::Point(c.Lat, c.lon, 4326)
                   .STDistance(geography::Point(nearby.Lat, nearby.lon, 4326))) <= 3000
        ) AS 'NearbyKioskCount_3km',

        -- Nearby kiosks within 1 km
        STUFF((
            SELECT ', ' + nearby.[Name]
            FROM spotless_production.dbo.LocationEntities nearby
            WHERE nearby.Id <> c.Id 
              AND nearby.IsDeleted = 0
              AND nearby.[Name] <> 'Spotless Test Location'
              AND (geography::Point(c.Lat, c.lon, 4326)
                   .STDistance(geography::Point(nearby.Lat, nearby.lon, 4326))) <= 1000
            FOR XML PATH('')
            ), 1, 2, '') AS 'NearbyKiosks_1km',

        -- Count of kiosks within 1 km
        (
            SELECT COUNT(DISTINCT nearby.Id)
            FROM spotless_production.dbo.LocationEntities nearby
            WHERE nearby.Id <> c.Id 
              AND nearby.IsDeleted = 0
              AND nearby.[Name] <> 'Spotless Test Location'
              AND (geography::Point(c.Lat, c.lon, 4326)
                   .STDistance(geography::Point(nearby.Lat, nearby.lon, 4326))) <= 1000
        ) AS 'NearbyKioskCount_1km',

        --count of Nearby registered tenants (abit hard to show active because this is retrospective)
        (
            SELECT COUNT(DISTINCT nearby.tenantId)
            FROM spotless_production.dbo.TenantAccountEntities nearby
            WHERE (nearby.tenantId <> 19068 or nearby.tenantId is null)
              --AND nearby.IsDeleted = 0
              --AND nearby.discontinued = 0
              AND (nearby.DeletionTime is null or cast(nearby.deletiontime AT TIME ZONE 'UTC' AT TIME ZONE 'GMT Standard Time' as date)>= '2025-01-01') --incl those who has deleted at any point in 2025
              AND nearby.IsTest = 0
              AND (geography::Point(c.Lat, c.lon, 4326) --assuminbg tenants' latest updated address = tenantlat & tenantlon, and that 
                   .STDistance(geography::Point(nearby.Lat, nearby.lon, 4326))) <= 1000
        ) AS 'NearbyTenantsCount_1km',
        (
            STUFF((
                select ','+ CONVERT(varchar(30), z.TenantLatLon, 126) from
                (
                    select y.TenantLatLon from
                    (
                        SELECT DISTINCT nearby.tenantId, concat(Lat, ',', Lon) as 'TenantLatLon'
                        FROM spotless_production.dbo.TenantAccountEntities nearby
                        WHERE (nearby.tenantId <> 19068 or nearby.tenantId is null)
                          --AND nearby.IsDeleted = 0
                          --AND nearby.discontinued = 0
                          AND (nearby.DeletionTime is null or cast(nearby.deletiontime AT TIME ZONE 'UTC' AT TIME ZONE 'GMT Standard Time' as date)>= '2025-01-01') --incl those who has deleted at any point in 2025
                          AND nearby.IsTest = 0
                          AND (geography::Point(c.Lat, c.lon, 4326)
                               .STDistance(geography::Point(nearby.Lat, nearby.lon, 4326))) <= 1000
                    )y
                )z FOR XML PATH ('')
            ), 1, 2, '') 
        ) AS 'NearbyTenantsLatLon_1km'

    FROM spotless_production.dbo.TransactionEntities a
    LEFT JOIN spotless_production.dbo.KioskEntities b
        ON b.Id = a.KioskEntityId
    LEFT JOIN spotless_production.dbo.LocationEntities c
        ON c.Id = b.LocationEntityId AND b.IsDeleted = 0
    WHERE CAST(a.transactiondate AT TIME ZONE 'UTC' AT TIME ZONE 'GMT Standard Time' AS date) >= '2025-01-01'
      AND CAST(a.transactiondate AT TIME ZONE 'UTC' AT TIME ZONE 'GMT Standard Time' AS date) < '2026-01-01'
      AND a.IsDeleted = 0 
      AND a.Test = 0
      AND a.transactiontype IN (4,6)
      AND a.tenantId <> 19068
      AND c.[Name] <> 'Spotless Test Location'
      AND c.Lat IS NOT NULL AND c.Lon IS NOT NULL
)x

"""

print("Fetching SQL data...")
sql_df = pd.read_sql(query, engine)
print(f"Fetched {len(sql_df)} kiosks")

# -------------------------
# STEP 2: Open population raster
# -------------------------
raster = rasterio.open(POP_RASTER)
print(f"Raster CRS: {raster.crs}")
print(f"Raster bounds: {raster.bounds}")

# -------------------------
# STEP 3: Transform kiosk coordinates to raster CRS
# -------------------------
# SQL coordinates are in EPSG:4326 (lat/lon)
lons = sql_df['kiosklon'].values
lats = sql_df['kiosklat'].values

# Transform to raster CRS
xs, ys = transform('EPSG:4326', raster.crs, lons, lats)
#xs, ys = transform('EPSG:4326', raster.crs, lons, lats)
coords_in_raster_crs = list(zip(xs, ys))

# -------------------------
# STEP 4: Sample raster
# -------------------------
pop_values = list(raster.sample(coords_in_raster_crs))
sql_df['PopulationDensity'] = [v[0] for v in pop_values]

# Optional: check for kiosks outside raster
outside_mask = sql_df['PopulationDensity'].isna() | (sql_df['PopulationDensity'] == 0)
print(f"Kiosks outside raster or zero population: {outside_mask.sum()}")

def compute_cleaning_metrics(sql_df, geojson_path, prefix):
    from shapely.geometry import shape
    import numpy as np
    from sklearn.neighbors import BallTree
    import json

    # Load file
    with open(geojson_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    cleaning_coords = []
    cleaning_names = []
    cleaning_postcodes = []

    # Handle both formats
    if 'features' in data:
        for feature in data['features']:
            geom = shape(feature['geometry'])
            centroid = geom.centroid

            lon, lat = centroid.x, centroid.y
            props = feature.get('properties', {})

            cleaning_coords.append((lat, lon))
            cleaning_names.append(props.get('name'))
            cleaning_postcodes.append(props.get('addr:postcode'))

    elif 'elements' in data:
        for el in data['elements']:
            if el['type'] == 'node':
                lat = el['lat']
                lon = el['lon']

                cleaning_coords.append((lat, lon))
                cleaning_names.append(el.get('tags', {}).get('name'))
                cleaning_postcodes.append(el.get('tags', {}).get('addr:postcode'))

    cleaning_coords = np.array(cleaning_coords)
    cleaning_coords = cleaning_coords[~np.isnan(cleaning_coords).any(axis=1)]

    if len(cleaning_coords) == 0:
        raise ValueError(f"No coordinates found in {geojson_path}")

    # Build BallTree
    cleaning_rad = np.radians(cleaning_coords)
    tree = BallTree(cleaning_rad, metric='haversine')

    kiosk_coords = sql_df[['kiosklat', 'kiosklon']].values
    kiosk_rad = np.radians(kiosk_coords)

    distances, indices = tree.query(kiosk_rad, k=1)
    dist_km = distances.flatten() * 6371
    nearest_idx = indices.flatten()

    # Assign columns with prefix
    sql_df[f'{prefix}_dist_km'] = dist_km
    sql_df[f'{prefix}_nearest_name'] = [cleaning_names[i] for i in nearest_idx]
    sql_df[f'{prefix}_nearest_postcode'] = [cleaning_postcodes[i] for i in nearest_idx]
    sql_df[f'{prefix}_nearest_lat'] = cleaning_coords[nearest_idx][:, 0]
    sql_df[f'{prefix}_nearest_lon'] = cleaning_coords[nearest_idx][:, 1]

    sql_df[f'{prefix}_YesOrNo_within_1km'] = (dist_km <= 1).astype(int)
    sql_df[f'{prefix}_YesOrNo_within_3km'] = (dist_km <= 3).astype(int)
    sql_df[f'{prefix}_log_dist'] = np.log1p(dist_km)

    radius = 3 / 6371
    counts = tree.query_radius(kiosk_rad, r=radius, count_only=True)
    sql_df[f'{prefix}_kioskcount_3km'] = counts

    radius_1km = 1 / 6371
    counts_1km = tree.query_radius(kiosk_rad, r=radius_1km, count_only=True)
    sql_df[f'{prefix}_kioskcount_1km'] = counts_1km


    return sql_df

# -------------------------
# STEP 5: Fast nearest x service (vectorised)
# -------------------------
print("Calculating detailing metrics...")
sql_df = compute_cleaning_metrics(sql_df, "detailing.geojson", "detailing")

print("Calculating cleaning metrics...")
sql_df = compute_cleaning_metrics(sql_df, "cleaning.geojson", "cleaning")

# -------------------------
# STEP 5.2: Additional Metrics
# -------------------------
print("Calculating additional metrics...")

# --- 1. Std Dev of TransactionMonth per kiosk ---
sql_df['Std_TransactionMonth'] = sql_df.groupby('kioskname')['TransactionMonth'].transform(
    lambda x: x.std()
)

# --- 2. Std Dev of Revenue (Value) per kiosk ---
sql_df['Std_Revenue'] = sql_df.groupby('kioskname')['Value'].transform(
    lambda x: x.std()
)


# -------------------------
# STEP 6: Calculate Grouped Mode (TransactionMonth)
# -------------------------
print("Calculating grouped transactionmonth mode...")
group_col = 'kioskname' 
value_col = 'TransactionMonth' 

sql_df['ModeTransactionMonth'] = sql_df.groupby(group_col)[value_col].transform(
    lambda x: x.mode().iat[0] if not x.mode().empty else None
)

# -------------------------
# STEP 7: Export to Excel
# -------------------------
sql_df.to_excel(OUTPUT_EXCEL, index=False)
print(f"Done! Population density and cleaning distance added. Saved to {OUTPUT_EXCEL}")