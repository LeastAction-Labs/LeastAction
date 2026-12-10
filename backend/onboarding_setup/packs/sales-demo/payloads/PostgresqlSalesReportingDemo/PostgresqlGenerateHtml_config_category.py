# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
payload = '''
{
  "data": {
    "report_title": "Category & Channel Performance - Multi-Metric Dashboard",
    "output_table": "fact_product_agg_reports",
    "output_parent_laui": "699a5c5b18ae7b86386cde1d",
    "report_style": {
      "theme": "modern_green",
      "header_bg_color": "#2E7D32",
      "header_text_color": "#FFFFFF",
      "row_bg_color_even": "#fafafa",
      "row_bg_color_odd": "#ffffff",
      "row_hover_color": "#E8F5E9",
      "border_color": "#C8E6C9",
      "font_family": "Arial, sans-serif"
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
      "date_filter": "date >= CURRENT_DATE - INTERVAL '7 days'",
      "limit": null
    },
    "metric_template": [
      {
        "display_name": "Computers Category - Revenue by Region",
        "dim_key_grouping": "dim_product::Computers::dim_region::dim_subregion::dim_store",
        "metric_key": "revenue",
        "cell_format": "${value:,.0f}",
        "cell_bg_color": "#E3F2FD",
        "cell_text_color": "#1565C0",
        "comment": "Computers across all regions"
      },
      {
        "display_name": "Computers - Profit Margin",
        "dim_key_grouping": "dim_product::Computers::dim_region::dim_subregion::dim_store",
        "metric_key": "profit",
        "cell_format": "${value:,.2f}",
        "cell_bg_color": "#C8E6C9",
        "cell_text_color": "#2E7D32",
        "comment": "Profit for Computers category"
      },
      {
        "display_name": "Accessories Category - Units Sold",
        "dim_key_grouping": "dim_product::Accessories::dim_region::dim_subregion::dim_store",
        "metric_key": "units_sold",
        "cell_format": "{value:,} units",
        "cell_bg_color": "#FFF9C4",
        "cell_text_color": "#F57F17",
        "comment": "Unit sales for Accessories"
      },
      {
        "display_name": "Accessories - MTD Revenue",
        "dim_key_grouping": "dim_product::Accessories::dim_region::dim_subregion::dim_store",
        "metric_key": "revenue_mtd",
        "cell_format": "${value:,.2f}",
        "cell_bg_color": "#FFE0B2",
        "cell_text_color": "#E65100",
        "comment": "Month-to-date cumulative"
      },
      {
        "display_name": "Furniture - Revenue Volatility (10D STD)",
        "dim_key_grouping": "dim_product::Furniture::dim_region::dim_subregion::dim_store",
        "metric_key": "revenue_std_10d",
        "cell_format": "${value:,.2f}",
        "cell_bg_color": "#F3E5F5",
        "cell_text_color": "#6A1B9A",
        "comment": "Revenue volatility indicator"
      },
      {
        "display_name": "Office Supplies - WOW Change",
        "dim_key_grouping": "dim_product::Office Supplies::dim_region::dim_subregion::dim_store",
        "metric_key": "revenue_wow",
        "cell_format": "${value:,.2f}",
        "cell_bg_color": "#E1F5FE",
        "cell_text_color": "#0277BD",
        "comment": "Week-over-week revenue change"
      },
      {
        "display_name": "All Categories - Total Revenue",
        "dim_key_grouping": null,
        "metric_key": "revenue",
        "cell_format": "${value:,.2f}",
        "cell_bg_color": "#2E7D32",
        "cell_text_color": "#FFFFFF",
        "text_bold": true,
        "text_size": "18px",
        "comment": "Grand total across all categories"
      },
      {
        "display_name": "All Categories - YTD Revenue",
        "dim_key_grouping": null,
        "metric_key": "revenue_ytd",
        "cell_format": "${value:,.2f}",
        "cell_bg_color": "#558B2F",
        "cell_text_color": "#FFFFFF",
        "text_bold": true,
        "text_size": "18px",
        "comment": "Year-to-date total"
      },
      {
        "display_name": "Total Profit",
        "dim_key_grouping": null,
        "metric_key": "profit",
        "cell_format": "${value:,.2f}",
        "cell_bg_color": "#1B5E20",
        "cell_text_color": "#FFFFFF",
        "text_bold": true,
        "text_size": "18px",
        "comment": "Total profit across everything"
      }
    ]
  }
}
'''