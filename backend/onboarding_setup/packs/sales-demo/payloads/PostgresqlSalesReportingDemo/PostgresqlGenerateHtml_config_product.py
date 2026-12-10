# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
payload = '''
  {
  "data": {
    "report_title": "Sales Performance Dashboard - Product & Region Analysis",
    "output_table": "fact_product_agg_reports",
    "output_parent_laui": "699a5c5b18ae7b86386cde1d",
    "report_style": {
      "theme": "corporate_blue",
      "header_bg_color": "#1565C0",
      "header_text_color": "#FFFFFF",
      "row_bg_color_even": "#f9f9f9",
      "row_bg_color_odd": "#ffffff",
      "row_hover_color": "#E3F2FD",
      "border_color": "#BBDEFB",
      "font_family": "Segoe UI, Arial, sans-serif"
    },
    "database": {
      "host": "localhost",
      "port": 5432,
      "database": "analytics_db",
      "user": "postgres",
      "password": "your_password_here"
    },
    "query": {
      "table": "fact_product_agg_daily",
      "date_filter": "date >= CURRENT_DATE - INTERVAL '30 days'",
      "limit": null
    },
    "metric_template": [
      {
        "display_name": "Laptop Pro 15 - Revenue by Region",
        "dim_key_grouping": "Laptop Pro 15::dim_category::dim_region::dim_subregion::dim_store",
        "metric_key": "revenue",
        "cell_format": "${value:,.2f}",
        "cell_bg_color": "#E8F5E9",
        "cell_text_color": "#2E7D32",
        "comment": "Shows all regions for Laptop Pro 15"
      },
      {
        "display_name": "Laptop Pro 15 - Revenue DOD",
        "dim_key_grouping": "Laptop Pro 15::dim_category::dim_region::dim_subregion::dim_store",
        "metric_key": "revenue_dod",
        "cell_format": "${value:,.2f}",
        "cell_bg_color": "#FFF3E0",
        "cell_text_color": "#E65100",
        "comment": "Day-over-day change"
      },
      {
        "display_name": "Laptop Pro 15 - Revenue YOY %",
        "dim_key_grouping": "Laptop Pro 15::dim_category::dim_region::dim_subregion::dim_store",
        "metric_key": "revenue_yoy_pct",
        "cell_format": "{value:.1f}%",
        "cell_bg_color": "#E3F2FD",
        "cell_text_color": "#1565C0",
        "comment": "Year-over-year percentage change"
      },
      {
        "display_name": "Electronics Category - Total Revenue",
        "dim_key_grouping": "dim_product::Electronics::dim_region::dim_subregion::dim_store",
        "metric_key": "revenue",
        "cell_format": "${value:,.2f}",
        "cell_bg_color": "#F3E5F5",
        "cell_text_color": "#6A1B9A",
        "text_bold": true,
        "comment": "All products in Electronics category"
      },
      {
        "display_name": "Electronics - 10-Day Rolling Average",
        "dim_key_grouping": "dim_product::Electronics::dim_region::dim_subregion::dim_store",
        "metric_key": "revenue_avg_10d",
        "cell_format": "${value:,.2f}",
        "cell_bg_color": "#FCE4EC",
        "cell_text_color": "#C2185B",
        "comment": "Smoothed revenue trend"
      },
      {
        "display_name": "North America Region - All Products Revenue",
        "dim_key_grouping": "dim_product::dim_category::North America::dim_subregion::dim_store",
        "metric_key": "revenue",
        "cell_format": "${value:,.2f}",
        "cell_bg_color": "#E0F2F1",
        "cell_text_color": "#00796B",
        "text_bold": true,
        "comment": "Regional total across all products"
      },
      {
        "display_name": "Grand Total Revenue",
        "dim_key_grouping": null,
        "metric_key": "revenue",
        "cell_format": "${value:,.2f}",
        "cell_bg_color": "#1565C0",
        "cell_text_color": "#FFFFFF",
        "text_bold": true,
        "text_size": "16px",
        "comment": "Overall total"
      },
      {
        "display_name": "Grand Total Units Sold",
        "dim_key_grouping": null,
        "metric_key": "units_sold",
        "cell_format": "{value:,} units",
        "cell_bg_color": "#558B2F",
        "cell_text_color": "#FFFFFF",
        "text_bold": true,
        "text_size": "16px",
        "comment": "Total units across everything"
      }
    ]
  }
}
'''