

def fix_forecast(forecast):
    """ 
    Removes duplicate forecast intervals
    """

    forecast_n = {n : v for n, v in enumerate(forecast)}
    forecast_new = []
    schedule_days = {}
    for k, v in forecast_n.items():
        target_day = v['targetStartTime'].split(' ')[0]
        target_start_time = v['targetStartTime'].split(' ')[1]
        if target_day not in schedule_days:
            schedule_days[target_day] = {}
        p_val = v['forecast_type']
        if p_val not in schedule_days[target_day]:
            # print(f'schedule_days[target_day]:{schedule_days[target_day]}')
            schedule_days[target_day][p_val] = []
        if target_start_time not in schedule_days[target_day][p_val]:
            schedule_days[target_day][p_val].append(target_start_time)
            forecast_new.append(v)
    return forecast_new
