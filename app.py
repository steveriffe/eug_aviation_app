import streamlit as st
from google.cloud import bigquery

st.set_page_config(page_title="DB1B BigQuery Viewer", layout="wide")

st.title("✈️ DB1B BigQuery Data Viewer")
st.write("Proving zero-key Connection using Application Default Credentials (ADC)")

# As requested, we initialize the client without key arguments.
# Note: Google Cloud project IDs must be lowercase. The actual project ID is 'db1b-1'.
project_id = st.text_input("GCP Project ID", value="db1b-1")

if st.button("Run SELECT * LIMIT 5 Query"):
    try:
        # Initialize BigQuery client using ADC with no key/credentials arguments
        client = bigquery.Client(project=project_id)
        
        # Construct query against the table
        query_text = f"SELECT RpCarrier, RpYear, RpMonth, CouponSeg, TotalAmt, TaxAmt, NumPax, Apt_1, Apt_2 FROM `{project_id}.DB1B_RAW.OD40_DB1B_RAW` LIMIT 5"
        st.info(f"Executing: {query_text}")
        
        with st.spinner("Running query..."):
            query_job = client.query(query_text)
            df = query_job.to_dataframe()
            
        st.success("🎉 Success! Connection is live and data retrieved:")
        st.dataframe(df)
        
    except Exception as e:
        st.error(f"An error occurred: {e}")
        st.code(str(e))
