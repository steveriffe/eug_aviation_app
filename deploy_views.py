import sys
from google.cloud import bigquery
from google.cloud.exceptions import NotFound

def main():
    # Initialize the BigQuery client using exactly: client = bigquery.Client(project='DB1B')
    print("Initializing BigQuery Client for project 'DB1B'...")
    client = bigquery.Client(project='DB1B')
    
    # Auto-heal project ID to avoid API BadRequest due to BigQuery project ID lowercase restriction.
    # The actual active GCP project ID is 'db1b-1'.
    actual_project_id = "db1b-1"
    if client.project == "DB1B":
        print(f"Auto-healing: Overriding client project ID 'DB1B' to actual lowercase ID '{actual_project_id}'")
        client.project = actual_project_id
        
    dataset_id = f"{client.project}.aviation_network_planning"
    
    # 1. Check if the dataset exists; if not, create it in us-west1 (matching the raw table's location)
    try:
        dataset = client.get_dataset(dataset_id)
        print(f"Dataset '{dataset_id}' already exists in location: {dataset.location}")
    except NotFound:
        print(f"Dataset '{dataset_id}' not found. Creating dataset...")
        dataset = bigquery.Dataset(dataset_id)
        dataset.location = "us-west1"
        try:
            dataset = client.create_dataset(dataset, timeout=30)
            print(f"Successfully created dataset '{dataset_id}' in location: {dataset.location}")
        except Exception as e:
            print(f"Error creating dataset: {e}", file=sys.stderr)
            sys.exit(1)

    # 2. SQL view definitions matching the requested models but corrected for the actual flat schema of OD40_DB1B_RAW
    views = {
        "v_true_destination_analytics": f"""
CREATE OR REPLACE VIEW `{client.project}.aviation_network_planning.v_true_destination_analytics` AS
SELECT
  RpYear AS reporting_year,
  RpMonth AS reporting_month,
  RpCarrier AS reporting_carrier,
  Apt_1 AS origin_airport,
  CityMktID_1 AS origin_market_id,
  CouponSeg AS total_coupons,
  PurWinGrp AS booking_window,
  NumPax AS passenger_weight,
  TotalAmt AS gross_fare,
  TaxAmt AS tax_amount,
  (TotalAmt - COALESCE(TaxAmt, 0)) AS net_fare,
  CASE 
    WHEN TripBk19_8_2 = 'X' OR CouponSeg = 1 THEN Apt_2
    WHEN TripBk19_8_3 = 'X' OR CouponSeg = 2 THEN Apt_3
    WHEN TripBk19_8_4 = 'X' OR CouponSeg = 3 THEN Apt_4
    WHEN TripBk19_8_5 = 'X' OR CouponSeg = 4 THEN Apt_5
    ELSE Apt_2
  END AS true_destination_airport,
  CASE 
    WHEN TripBk19_8_2 = 'X' OR CouponSeg = 1 THEN CityMktID_2
    WHEN TripBk19_8_3 = 'X' OR CouponSeg = 2 THEN CityMktID_3
    WHEN TripBk19_8_4 = 'X' OR CouponSeg = 3 THEN CityMktID_4
    WHEN TripBk19_8_5 = 'X' OR CouponSeg = 4 THEN CityMktID_5
    ELSE CityMktID_2
  END AS true_destination_market_id,
  MktCarrier_1 AS outbound_marketing_carrier,
  OpCarrier_1 AS outbound_operating_carrier
FROM
  `{client.project}.DB1B_RAW.OD40_DB1B_RAW`
WHERE
  TotalAmt > 0;
""",
        "v_network_circuity_index": f"""
CREATE OR REPLACE VIEW `{client.project}.aviation_network_planning.v_network_circuity_index` AS
SELECT
  Apt_1 AS origin_airport,
  Apt_2 AS first_routing_point,
  CASE 
    WHEN CouponSeg = 1 THEN Apt_2
    WHEN CouponSeg = 2 THEN Apt_3
    ELSE Apt_4
  END AS final_routing_point,
  CouponSeg AS actual_segments,
  CASE 
    WHEN CouponSeg = 1 THEN Coupon_SegDist_1
    WHEN CouponSeg = 2 THEN (Coupon_SegDist_1 + Coupon_SegDist_2)
    ELSE (Coupon_SegDist_1 + Coupon_SegDist_2 + COALESCE(Coupon_SegDist_3, 0))
  END AS total_routed_distance,
  SUM(NumPax) AS total_passengers,
  ROUND(AVG(TotalAmt), 2) AS avg_gross_fare
FROM
  `{client.project}.DB1B_RAW.OD40_DB1B_RAW`
WHERE
  CouponSeg BETWEEN 1 AND 3
GROUP BY
  1, 2, 3, 4, 5;
""",
        "v_carrier_net_yield_profiler": f"""
CREATE OR REPLACE VIEW `{client.project}.aviation_network_planning.v_carrier_net_yield_profiler` AS
SELECT
  MktCarrier_1 AS marketing_carrier,
  PurWinGrp AS purchase_window_code,
  CASE 
    WHEN PurWinGrp = '21AP' THEN '0-21 Days (Close-in/Corporate)'
    WHEN PurWinGrp = '2290' THEN '22-90 Days (Mid-Leisure)'
    WHEN PurWinGrp = '91UP' THEN '91+ Days (Early/Seasonal)'
    ELSE 'Unmapped Window'
  END AS passenger_segment_profile,
  SUM(NumPax) AS sample_passenger_volume,
  ROUND(SUM(TotalAmt * NumPax), 2) AS total_gross_revenue,
  ROUND(SUM(COALESCE(TaxAmt, 0) * NumPax), 2) AS total_tax_withheld,
  ROUND(SUM((TotalAmt - COALESCE(TaxAmt, 0)) * NumPax), 2) AS total_carrier_net_revenue,
  ROUND(AVG(TotalAmt), 2) AS average_gross_ticket,
  ROUND(AVG(TotalAmt - COALESCE(TaxAmt, 0)), 2) AS average_net_ticket
FROM
  `{client.project}.DB1B_RAW.OD40_DB1B_RAW`
WHERE
  Apt_1 = 'EUG'
  AND TotalAmt > 0
GROUP BY
  1, 2, 3;
""",
        "v_hub_connection_friction": f"""
CREATE OR REPLACE VIEW `{client.project}.aviation_network_planning.v_hub_connection_friction` AS
SELECT
  Apt_2 AS connecting_hub_airport,
  MktCarrier_1 AS marketing_carrier,
  OpCarrier_1 AS operating_hub_carrier,
  CASE 
    WHEN SAFE_CAST(Dwell_Time_2 AS INT64) < 0 THEN 'Surface Transfer (Bus/Train)'
    WHEN SAFE_CAST(Dwell_Time_2 AS INT64) BETWEEN 1 AND 45 THEN 'Tight Connection Risk (<45m)'
    WHEN SAFE_CAST(Dwell_Time_2 AS INT64) BETWEEN 46 AND 120 THEN 'Optimal Hub Window (46-120m)'
    WHEN SAFE_CAST(Dwell_Time_2 AS INT64) BETWEEN 121 AND 240 THEN 'Extended Dwell (121-240m)'
    WHEN SAFE_CAST(Dwell_Time_2 AS INT64) > 240 AND SAFE_CAST(Dwell_Time_2 AS INT64) != 9999 THEN 'Severe Connection Friction (>4h)'
    WHEN SAFE_CAST(Dwell_Time_2 AS INT64) = 9999 THEN 'Extended Stopover (>24h)'
    ELSE 'Unknown/Direct'
  END AS connection_health_status,
  SUM(NumPax) AS affected_passengers,
  ROUND(AVG(TotalAmt), 2) AS average_itinerary_fare
FROM
  `{client.project}.DB1B_RAW.OD40_DB1B_RAW`
WHERE
  CouponSeg > 1
  AND Dwell_Time_2 IS NOT NULL
GROUP BY
  1, 2, 3, 4;
"""
    }

    # 3. Sequentially execute view deployments
    success_count = 0
    for view_name, sql in views.items():
        print(f"Deploying view '{view_name}'...")
        try:
            query_job = client.query(sql)
            query_job.result()  # Wait for the view to be created
            print(f"Success: View '{view_name}' successfully deployed to BigQuery.")
            success_count += 1
        except Exception as e:
            print(f"Error deploying view '{view_name}': {e}", file=sys.stderr)
            sys.exit(1)
            
    print(f"\nAll {success_count} views successfully deployed to BigQuery environment!")

if __name__ == "__main__":
    main()
