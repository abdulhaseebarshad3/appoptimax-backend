# scraper/kpi_calculations.py

def calculate_dau(user_engagement_data):
    # Logic to calculate Daily Active Users (DAU)
    return user_engagement_data.get('daily_active_users', 0)

def calculate_mau(user_engagement_data):
    # Logic to calculate Monthly Active Users (MAU)
    return user_engagement_data.get('monthly_active_users', 0)

def calculate_retention_rate(user_engagement_data):
    # Logic to calculate Retention Rate
    total_users = user_engagement_data.get('total_users', 1)  # Avoid division by zero
    retained_users = user_engagement_data.get('retained_users', 0)
    return (retained_users / total_users) * 100 if total_users else 0

def calculate_churn_rate(user_engagement_data):
    # Logic to calculate Churn Rate
    total_users = user_engagement_data.get('total_users', 1)  # Avoid division by zero
    churned_users = user_engagement_data.get('churned_users', 0)
    return (churned_users / total_users) * 100 if total_users else 0

def calculate_avg_session_duration(user_engagement_data):
    # Logic to calculate Average Session Duration
    total_duration = user_engagement_data.get('total_duration', 0)  # Total seconds
    total_sessions = user_engagement_data.get('total_sessions', 1)  # Avoid division by zero
    return total_duration / total_sessions if total_sessions else 0

def calculate_user_acquisition_cost(marketing_data):
    # Logic to calculate User Acquisition Cost (UAC)
    total_spend = marketing_data.get('total_spend', 1)  # Avoid division by zero
    new_users = marketing_data.get('new_users', 1)  # Avoid division by zero
    return total_spend / new_users if new_users else 0

def calculate_lifetime_value(app_data, user_engagement_data):
    # Logic to calculate Lifetime Value (LTV)
    arpu = calculate_arpu(app_data, user_engagement_data)  # Call ARPU calculation
    average_lifespan = user_engagement_data.get('average_lifespan', 12)  # in months
    return arpu * average_lifespan

def calculate_arpu(app_data, user_engagement_data):
    # Logic to calculate Average Revenue Per User (ARPU)
    total_revenue = app_data.get('revenue', 0)  # Replace with actual revenue
    total_users = user_engagement_data.get('total_users', 1)  # Avoid division by zero
    return total_revenue / total_users if total_users else 0

def calculate_conversion_rate(app_data, impressions):
    # Logic to calculate Conversion Rate
    installs = int(app_data['installs'])  # Make sure installs are an integer
    return (installs / impressions) * 100 if impressions else 0
