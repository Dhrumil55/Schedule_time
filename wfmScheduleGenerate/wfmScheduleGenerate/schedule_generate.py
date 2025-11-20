#!/usr/bin/env python3
# schedule_generate.py
#    lambda function to fetch inputs for the scheduler algorithm, instantiate
#    a specified algorithm plugin, feed the inputs, generate agent:shift and
#    agent:task schedules.

import sys, os
sys.path.append(os.path.join(os.path.dirname(__file__), '.', 'lib'))
import lib
import awswrangler as wr
import traceback
from helper.wfm import WFMHelper
from datetime import timedelta, datetime
import helper.constant as WFMConstant
from lib.SchedulerAlgorithmInterface import ISchedulerAlgorithm
# from SchedulerAlgorithmInterface2 import ISchedulerAlgorithm2
from schedule_helper import ScheduleHelper    # for accessing inputs data to scheduler
import logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# DATALOCATION = 'payloads'   # NOTE: real code will get JSON data from WFM db


class ScheduleGenerate:
	@staticmethod
	def generate_schedule(event, context):
		logger.info( f"event = {event}" )
		logger.info( f"scheduleRequestId={event['scheduleRequestId']}, pluginId={event['pluginId']},"
			+ f" pluginName={event['pluginName']}" )
		pluginVersionName = event['pluginName']
		email_id = event['email']

		# Create Inputs Before starting any algo
		# This will fetch the details from db and return the json
		logger.info( f"connecting to database ...")
		postgres_secret_id=WFMConstant.WFM_POSTGRES_SECRETID
		con = wr.postgresql.connect( secret_id = postgres_secret_id, timeout=900 )
		with con.cursor() as cursor:

			try:
				customer_id = event['customerId']
				wfmConfigId = event['wfmConfigId']
				scheduleRequestId = str(event['scheduleRequestId'])

				wfmConfig_table = WFMConstant.WFM_CONFIG_TABLE
				created_timestamp = WFMHelper.get_customer_timestamp(wfmConfig_table, customer_id, wfmConfigId)
				created_timestamp = str(created_timestamp)
				event['created_timestamp'] = created_timestamp

				now = datetime.now()
				dateId = now.strftime("%d-%m-%Y %H:%M:%S")
				scheduleLogPath = 'schedule input/' + customer_id + '/' + wfmConfigId + '/' + scheduleRequestId + '/' + dateId + '/'

				logger.info( f"gathering inputs etc for the scheduler ...")
				my_algo_setup, validation, workgroupIds, input = ScheduleHelper.load_input_details(con, cursor, event,
					context, email_id, scheduleLogPath)
				event["scheduleStartDate"]=input['scheduleStartDate']
				event["scheduleEndDate"]=input['scheduleEndDate']
				event['wfmConfig'] = my_algo_setup['wfmConfig']
				if validation == False:
					return

				ScheduleHelper.execute_insert_schedule_adherance_staging( con, cursor, event )
			
				schedule_generate_tracker_id = ScheduleHelper.execute_insert_schedule_generate_tracker( 
					con, cursor, event )
				workplansnap_shot_data = ScheduleHelper.execute_workplansnap_shot_data( 
					con, cursor, event, schedule_generate_tracker_id, workgroupIds )

				# Set and Get scheduler inputs and type check them
				# use name to load & create algo instance
				logger.info( f"loading scheduler plugin {pluginVersionName}  ...")
				
				my_algo = ISchedulerAlgorithm.load_algo_instance( pluginVersionName )
				# interval_fix = None
				# if event['wfmConfig'].get('scheduleConfig') is not None:
				# 	scheduleConfig=event['wfmConfig'].get('scheduleConfig')
				# 	interval_fix = scheduleConfig.get('intervalFix')
				# 	if interval_fix is not None and interval_fix ==True:
				# 		my_algo = ISchedulerAlgorithm2.load_algo_instance( pluginVersionName )
				# 		logger.info( f"loading scheduler with interval fix.........")
				# 		print( f"loading scheduler with interval fix.........")

				# if my_algo is None: 
				# 	my_algo = ISchedulerAlgorithm.load_algo_instance( pluginVersionName )
				# 	logger.info( f"loading scheduler without interval fix.........")
				# 	print( f"loading scheduler without interval fix.........")
				
				algo_name = my_algo.get_name()
				algo_description = my_algo.get_description()
				
				ScheduleHelper.execute_agents_snap_shot(con,cursor,event,my_algo_setup['allagents'],postgres_secret_id)
			
				logger.info( f"feeding data to the plugin algo..." )

				# feed schedule request JSON to the algo plugin
				schedulerequest = my_algo_setup['schedulerequest']
				my_algo.set_schedulerequest( schedulerequest )

				# load configs to algo, including time interval  
				if 'wfmConfig' in my_algo_setup:
					wfmconfig = my_algo_setup['wfmConfig']
					my_algo.set_schedule_config( wfmconfig )
				
				# feed workplan to the algo   (prod version will fetch from WFM db)
				workplan=my_algo_setup['workplan']
				my_algo.set_workplan( workplan )
				
				allagents = my_algo_setup['allagents']
				my_algo.set_workgroup_agents( allagents )

				# if 'timeofftaskdetails' in my_algo_setup:
				# 	timeofftaskdetails = my_algo_setup['wfmConfig']
				# 	my_algo.set_timeoff_agents( timeofftaskdetails )
				
				# load in rules from file
				rules = my_algo_setup['rules']
				my_algo.set_rules( rules )
				
				# load in the task details
				taskdetails = my_algo_setup['taskdetails']
				my_algo.set_taskdetails( taskdetails )
				
				forecast = 	my_algo_setup['forecast']				
				quantile = 'p' + schedulerequest[0]['quantile'].split('.')[1]+'0'
				my_algo.set_forecast( forecast,  quantile)			
		
				# given the above inputs, execute algo to generate the 
				# agent X day-shifts work/no-work schedule
				logger.info( f"computing agent x day-shifts work/no-work schedule..." )
				my_algo.compute_scheduled_agent_shifts()
				agent_shifts_schedule = my_algo.get_agent_shifts_schedule()
				status_agent_shifts = my_algo.get_agent_shifts_optimal_feasible_status()
				logger.info( f"status_agent_shifts = {status_agent_shifts}." )
		
				# generate time-interval X agent tasks schedule
				logger.info( f"computing agent x tasks schedule..." )
				my_algo.compute_scheduled_agent_tasks()
				ScheduleHelper.saveInput(event,str(my_algo.scheduled_agent_tasks),scheduleLogPath,
					'output')

				logger.info( f"collecting results..." )
				scheduled_activities_json = my_algo.get_agent_tasks_schedule()
				status_agent_tasks = my_algo.get_agent_tasks_optimal_feasible_status()
				logger.info( f"status_agent_tasks = {status_agent_tasks}." )

				# print('scheduled_activities_json.....',scheduled_activities_json)								
				event['min_interval'] = my_algo.min_workplan_task_duration

				ScheduleHelper.save_schedule( event, schedule_generate_tracker_id, 
					my_algo_setup,pluginVersionName,workgroupIds, context, email_id, scheduled_activities_json )

			except Exception as e:
				traceback.print_exc()
				error = traceback.format_exc()
				logger.info( f"Errors: {error}" )
				message_list = [ "Schedule Service failed because of Internal Error" ]
				event['message_list'] = message_list
				ScheduleHelper.update_schedule_request(cursor, event, context, email_id, "failed")
				return

			finally:
				con.commit()
				con.close()



def schedule_generate(event, context):
	event['postgresSchema']= os.environ["postgresSchema"]
	event['postgresSecretId']= os.environ["postgresSecretId"]
	event['region']= os.environ["region"]
	event['s3DataBucket']= os.environ["s3DataBucket"]
	event['source_email']= os.environ["source_email"]
	event['uiUrl']= os.environ["uiUrl"]
	event['awsAccountID']= context.invoked_function_arn.split(":")[4]
	ScheduleGenerate.generate_schedule(event, context)
	
