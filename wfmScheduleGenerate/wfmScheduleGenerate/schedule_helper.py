#!/usr/bin/env python3
# schedule_helper.py
#   Purpose:  provides a class with a number of static methods for encapsulating
#             various database interfacing capabilities used by the scheduler.
#   This version reverts the changes underway to support multiple workgroups per
#   Schedule Request and allows the scheduler algorithm to work again.
#   Originally by Nilesh circa 2023-07-19.
#   Adding more logging to help locate the inputs in S3

import json
import os
from datetime import datetime, timedelta
from helper.wfm import WFMHelper
from helper.s3 import AWSS3Helper
import helper.constant as WFMConstant
from helper.dynamoDb import AWSDynamoDBHelper
from helper.decimal_encoder import DecimalEncoder
import awswrangler as wr
import pandas as pd
import traceback
import logging
from bs4 import BeautifulSoup
import re
import ast 

logger = logging.getLogger()
logger.setLevel(logging.INFO)

task_category_id_map={}
schedule_input_validation = True
validation_failed_list=[]
schedule_input_validation_message = '' 
message_key_list=[]

class ScheduleHelper:
	@staticmethod
	def load_input_details(con, cursor, input, context, email_id,scheduleLogPath):		
		"""given customer id, config id and schedule request as input and return all 
		   payloads related informations"""
		try:
			global schedule_input_validation
			global schedule_input_validation_message
			global validation_failed_list
			schedule_input_validation_message = ''
			validation_failed_list = []
			schedule_input_validation = True
			
			"""given customer id, config id and schedule request as input and return all payloads releated informations"""
			customer_id = input['customerId']
			wfmConfigId = input['wfmConfigId']
			schedule_request_id = input['scheduleRequestId']

			''' table list '''
			scheduleRequest_table = WFMConstant.SCHEDULE_REQUEST_TABLE
			workgroup_table = WFMConstant.WORKGROUP_TABLE
			workgroup_agents_table = WFMConstant.WORKGROUP_AGENTS_TABLE
			workgroup_rules_table = WFMConstant.WORKGROUP_RULES_TABLE
			agents_table= WFMConstant.AGENTS_TABLE
			forecast_request_table = WFMConstant.STAFFING_REQUEST_TABLE
			shiftProfile_table = WFMConstant.SHIFT_PROFILE_TABLE
			workplan_table = WFMConstant.WORKPLAN_TABLE
			shiftdaysTable = WFMConstant.SHIFT_DAYS_TABLE
			shift_task_table =  WFMConstant.SHIFT_DAYS_2_TASK_TABLE
			forecast_details_table =  WFMConstant.STAFFING_REQUEST_FORECAST_DETAILS_TABLE
			task_table = WFMConstant.TASK_TABLE
			task_category_table = WFMConstant.TASK_CATEGORY_TABLE
			schedule_request_workgroup_table = WFMConstant.SCHEDULE_REQUEST_WORKGROUP_TABLE
			workplan_agents_table = WFMConstant.WORKPLAN_AGENTS_TABLE
			timeoff_status_table = WFMConstant.TIMEOFF_STATUS_TABLE
			timeoff_request_table = WFMConstant.TIMEOFF_REQUEST_TABLE
			workgroupIds = None
			workplanIds = None
			input["scheduleStartDate"]=None
			input["scheduleEndDate"]=None
			staffingrequestId=None
			forecast_quantile=None
			
			algo_input={}
			logger.info( f"getting schedule request details..." )
			
			wfm_config = AWSDynamoDBHelper.queryRecordWithSortKeyBeginWith('wfmConfig','customerId','wfmConfigId',str(customer_id),str(wfmConfigId))			
			algo_input['wfmConfig'] = wfm_config[0]

			algo_input['schedulerequest'] = ScheduleHelper.get_schedule_request_details(
				cursor,customer_id, wfmConfigId,
				schedule_request_id, scheduleRequest_table, schedule_request_workgroup_table)
			if len(algo_input['schedulerequest']) > 0:
				input["scheduleStartDate"]=algo_input['schedulerequest'][0]['startTimestamp']
				input["scheduleEndDate"]=algo_input['schedulerequest'][0]['endTimestamp']	
				staffingrequestId = algo_input['schedulerequest'][0]['staffingRequestId']	
				forecast_quantile = algo_input['schedulerequest'][0]['quantile']
						
			if forecast_quantile is None or len(forecast_quantile)==0:
				validation_failed_list.append("Quantile")
				schedule_input_validation = False
			else:
				forecast_quantile = int(float(forecast_quantile)*100)
				forecast_quantile = 'p' + str(forecast_quantile)
			
			if schedule_input_validation and ScheduleHelper.validation(staffingrequestId,'staffingrequestId'):
				logger.info( f"getting forecast details..." )
				algo_input['forecast']=ScheduleHelper.get_forecast_details(cursor,customer_id,wfmConfigId,staffingrequestId,forecast_details_table,forecast_request_table, forecast_quantile,algo_input)
				ScheduleHelper.validation(algo_input['forecast'],'forecast')

			workgroupIds,workgroupDetails = ScheduleHelper.get_all_workgroup(cursor,schedule_request_workgroup_table,workgroup_agents_table,customer_id,wfmConfigId,schedule_request_id)
			
			if schedule_input_validation and ScheduleHelper.validation(workgroupDetails,'workgroupId'):
				logger.info( f"getting allagents..." )
				workplanIds,algo_input['allagents']=ScheduleHelper.get_all_agents(cursor,customer_id,wfmConfigId,workgroupIds,workgroup_agents_table,agents_table,workgroup_table,workgroup_rules_table,workplan_table,workplan_agents_table,algo_input['schedulerequest'])
				ScheduleHelper.validation(algo_input['allagents'],'allagents')	
				algo_input['rules']=ScheduleHelper.get_workgroup_rules(cursor,customer_id,wfmConfigId,workgroupIds,workgroup_rules_table,workgroup_table)
				#ScheduleHelper.validation(algo_input['rules'],'rules')

			if schedule_input_validation and ScheduleHelper.validation(workplanIds,'workplanId'):
				logger.info( f"getting workplan details..." )
				algo_input['workplan']=ScheduleHelper.get_workplan_details(cursor,customer_id,wfmConfigId,workplanIds,schedule_request_id,shiftProfile_table,workplan_table,shiftdaysTable,shift_task_table,task_table,workgroup_table,schedule_request_workgroup_table)
				ScheduleHelper.validation(algo_input['workplan'],'workplan')					

			logger.info( f"getting taskdetails..." )
			algo_input['taskdetails']=ScheduleHelper.get_task_details(cursor,task_table,task_category_table,customer_id, wfmConfigId)
			ScheduleHelper.validation(algo_input['taskdetails'],'taskdetails')

			algo_input['timeofftaskdetails'] ={}
			if schedule_input_validation and algo_input.get("allagents",None) != None:
				logger.info( f"getting timeoff task..." )
				user_id_tuple_list=pd.DataFrame(algo_input['allagents'])
				user_id_tuple_list = user_id_tuple_list.groupby(user_id_tuple_list["agentId"])
				user_id_tuple_list = user_id_tuple_list["agentId"].transform(lambda x: ', '.join(x)).tolist()
				user_id_tuple_list = WFMHelper.list_to_tuple(user_id_tuple_list)
		
				algo_input['timeofftaskdetails']=ScheduleHelper.get_timeoff_task_details(cursor,timeoff_status_table,timeoff_request_table,task_table,customer_id, wfmConfigId,user_id_tuple_list,algo_input['schedulerequest'][0]['startTimestamp'],algo_input['schedulerequest'][0]['endTimestamp'])
				#ScheduleHelper.validation(algo_input['timeofftaskdetails'],'timeofftaskdetails')

			if schedule_input_validation == False: 
				logger.info( f"getting validation failed list..." )
				schedule_input_validation_message = ''
				for item in validation_failed_list:
					schedule_input_validation_message += str(item) + ", "
				schedule_input_validation_message = schedule_input_validation_message[:-2] + ' are not available'
				ScheduleHelper.update_schedule_request(cursor,input, context, email_id,'failed')
		
			try:
				ScheduleHelper.saveInput(input,algo_input['schedulerequest'],scheduleLogPath,'schedulerequest')
				ScheduleHelper.saveInput(input,algo_input['forecast'],scheduleLogPath,'forecast')
				ScheduleHelper.saveInput(input,algo_input['allagents'],scheduleLogPath,'allagents')
				ScheduleHelper.saveInput(input,algo_input['rules'],scheduleLogPath,'rules')
				ScheduleHelper.saveInput(input,algo_input['workplan'],scheduleLogPath,'workplan')
				ScheduleHelper.saveInput(input,algo_input['taskdetails'],scheduleLogPath,'taskdetails')
				ScheduleHelper.saveInput(input,algo_input['workplan'],scheduleLogPath,'workplan')
				ScheduleHelper.saveInput(input,algo_input['timeofftaskdetails'],scheduleLogPath,'timeofftaskdetails')
				ScheduleHelper.saveInput(input,algo_input['wfmConfig'],scheduleLogPath,'wfmConfig')
			except Exception as e:
				logger.error("Exception in saving inputs: %s", e)
				logger.error("algo_input: %s", algo_input)				
				pass				
			return algo_input,schedule_input_validation,workgroupIds,input
		except Exception as e:
			traceback.print_exc()
			error = traceback.format_exc()
			logger.info( f"Errors: {error}" )			
			schedule_input_validation = False
			schedule_input_validation_message='Schedule Generation failed because some inputs are not valid'
			ScheduleHelper.update_schedule_request(cursor,input, context, email_id,'failed')
			return algo_input,schedule_input_validation,None,None
	
	@staticmethod
	def get_schedule_request_details(
			cursor,customer_id,wfmConfigId,schedule_request_id, scheduleRequest_table, scheduleRequestWorkgroup_table):
		logger.info( f"querying db for all schedule request ..." )
		_query = f'''
				{'SELECT sch.customer_id as customerId, sch.wfm_config_id as wfmConfigId, sch.schedule_request_id as scheduleRequestId, '}
						{'sch.staffing_request_id as staffingRequestId,'}
						{'sch.schedule_name as scheduleName, forecast_type as quantile, '}
						{'sch.description as description, sch.message as message, sch.start_timestamp as startTimestamp, sch.end_timestamp as endTimestamp,sch.status as status,'}
						{'srwg.workgroup_id as workgroupId,sch.active_users_only AS activeUsersOnly'}
				{'FROM'} {scheduleRequest_table} {'AS sch'}
				{'JOIN'} {scheduleRequestWorkgroup_table} {'as srwg '}
						{'ON sch.schedule_request_id = srwg.schedule_request_id'}
				{'WHERE sch.customer_id ='} {customer_id} 
						{'AND sch.wfm_config_id ='} '{wfmConfigId}'
						{'AND sch.schedule_request_id ='} {schedule_request_id} 
				{';'}'''
		logger.info( f"querying db for get_schedule_request_details... = {_query}" )	
		cursor.execute(_query)		
		result_get = cursor.fetchall()
		result_get = list(result_get)
		attributes=[]
		if len(result_get) > 0:
			df1 = pd.DataFrame(result_get, columns=['customerId', 'wfmConfigId', 'scheduleRequestId', 'staffingRequestId', 'scheduleName','quantile','description','message','startTimestamp','endTimestamp','status', 'workgroupId','activeUsersOnly'])
			df = df1.groupby(['customerId', 'wfmConfigId', 'scheduleRequestId', 'staffingRequestId', 'scheduleName','quantile','description','message','startTimestamp','endTimestamp','status','activeUsersOnly'])['workgroupId'].agg(list).reset_index()
			df['startTimestamp'] = pd.to_datetime(df['startTimestamp'], errors='coerce')			
			df['startTimestamp'] = df['startTimestamp'].dt.strftime('%m/%d/%Y')
			df['endTimestamp'] = pd.to_datetime(df['endTimestamp'], errors='coerce')			
			df['endTimestamp'] = df['endTimestamp'].dt.strftime('%m/%d/%Y')
			df['scheduleRequestId']=pd.to_numeric(df['scheduleRequestId'], errors='coerce').astype(pd.Int64Dtype())
			df['staffingRequestId']=pd.to_numeric(df['staffingRequestId'], errors='coerce').astype(pd.Int64Dtype())
			df['workgroupId']=pd.to_numeric(df['workgroupId'], errors='coerce').astype(pd.Int64Dtype())
			attributes = df.to_json(orient='records')
			attributes = json.loads(attributes)		
		
		return attributes

	@staticmethod
	def get_all_agents(cursor,customer_id,wfmConfigId,workgroupIds,workgroup_agents_table,
		    agents_table,workgroup_table,workgroup_rules_table,workplan_table,workplan_agents_table,algo_input):
		workgroupIds = WFMHelper.list_to_tuple(workgroupIds)
		allagents = {}
		active_users_only=algo_input[0]['activeUsersOnly']
		logger.info( f"querying db for all agents..." )
		allagents=None
		tup=None
		try:
			
			query=f"""
			{'SELECT agt.customer_id AS customerId,agt.wfm_config_id AS wfmConfigId,wgat.workgroup_id as workgroupId,wg.workgroup_name AS workgroupName,'}
					{'COALESCE(wpa.workplan_id, wg.workplan_id) AS workplan_id,COALESCE(wpa.workplan_id, wg.workplan_id) AS workplanId,'}
					{'wp.workplan_name AS workplanName,agt.agent_id as agentId,'}
					{'agt.state as state,agt.agent_name as agentName,agt.emailid as emailId,agt.division_name as divisionName,agt.division_id as divisionId,'}
					{'wgr.rule_id as ruleId, wgr.rule_name as ruleName,'}
					{'wgr.rule_unit as ruleUnit, wgr.rule_boundary as ruleBoundary,'}
					{'wgr.rule_value as ruleValue, wgr.rule_type as ruleType,'}
					{'agt.created_timestamp as createdTimestamp,agt.created_by as createdBy,'}
					{'agt.updated_timestamp as updatedTimestamp,agt.updated_by as updatedBy '}
			{'FROM'} {agents_table} {'AS agt'}
			{'LEFT JOIN'} {workplan_agents_table} {'AS wpa '}
				{'ON agt.agent_id = wpa.agent_id '}
				{'AND agt.customer_id=wpa.customer_id'}
				{'AND agt.wfm_config_id=wpa.wfm_config_id'}
			{'LEFT JOIN'} {workgroup_agents_table} {'AS  wgat '}
				{'ON agt.agent_id = wgat.agent_id '}
				{'AND agt.customer_id=wgat.customer_id'}
				{'AND agt.wfm_config_id=wgat.wfm_config_id'}
			{'LEFT JOIN'} {workgroup_table} {'AS wg '}
				{'ON  wg.workgroup_id = wgat.workgroup_id  '}
				{'AND agt.customer_id=wgat.customer_id'}
				{'AND agt.wfm_config_id=wgat.wfm_config_id'}
			{'LEFT JOIN'} {workplan_table} {'AS wp '}
				{'ON wp.workplan_id = COALESCE(wpa.workplan_id, wg.workplan_id)'}
				{'AND agt.customer_id=wp.customer_id'}
				{'AND agt.wfm_config_id=wp.wfm_config_id'}
			{'LEFT JOIN'} {workgroup_rules_table} {'AS wgr '}
				{'ON wg.workgroup_id = wgr.workgroup_id'}
				{'AND agt.customer_id = wgr.customer_id'}
				{'AND agt.wfm_config_id = wgr.wfm_config_id'}
			{'WHERE agt.customer_id ='} {customer_id}
				{'AND agt.wfm_config_id ='} '{wfmConfigId}'
				{'AND wgat.workgroup_id IN '} {workgroupIds}				
			"""
	
			if active_users_only == True:
				active_agents_query=f'''
					{'AND agt.state='}'{'active'}'
					'''
				query=query+active_agents_query
			logger.info( f"querying db for get_all_agents... = {query}" )	
			cursor.execute(query)
			
			result_get = cursor.fetchall()
			result_get = list(result_get)
			tup = None
			if len(result_get) > 0:
				df = pd.DataFrame(result_get, columns=['customerId','wfmConfigId', 'workgroupId','workgroupName','workplan_id','workplanId','workplanName',
				'agentId','state','agentName','emailId', 'divisionName', 'divisionId','ruleId','ruleName','ruleUnit','ruleBoundary','ruleValue','ruleType',
				'createdTimestamp','createdBy','updatedTimestamp','updatedBy'])
				df['workgroupId']=pd.to_numeric(df['workgroupId'], errors='coerce').astype(pd.Int64Dtype())
				df['workplan_id']=pd.to_numeric(df['workplan_id'], errors='coerce').astype(pd.Int64Dtype())
				df['workplanId']=pd.to_numeric(df['workplanId'], errors='coerce').astype(pd.Int64Dtype())
				df['ruleId']=pd.to_numeric(df['ruleId'], errors='coerce').astype(pd.Int64Dtype())
				df['updatedTimestamp'] = pd.to_datetime(df['updatedTimestamp'], errors='coerce')
				df['updatedTimestamp'] = df['updatedTimestamp'].dt.strftime('%m/%d/%Y')
				df['createdTimestamp'] = pd.to_datetime(df['createdTimestamp'], errors='coerce')
				df['createdTimestamp'] = df['createdTimestamp'].dt.strftime('%m/%d/%Y')
				
				workplanids=df['workplan_id']
				workplanids=list(workplanids.drop_duplicates())
				
				if None in workplanids:
					workplanids.remove(None)
				if len(workplanids) == 0:
					tup = None
				else:
					tup = str(tuple(workplanids))
					if len(workplanids) == 1:
						tup = tup.replace(',','')
						
				group_columns = ['customerId','wfmConfigId', 'workgroupId','workgroupName','workplan_id','workplanId','workplanName','agentId','state','agentName','emailId', 'divisionName', 'divisionId','createdTimestamp','createdBy','updatedTimestamp','updatedBy']
				def create_rule_data(group, group_columns):
					other_columns = [col for col in group.columns if col not in group_columns]
					rule_data = []
					for _, row in group.iterrows():
						rule_dict = {col: row[col] for col in other_columns}
						if rule_dict.get('ruleName') is not None:
							rule_data.append(rule_dict)						
					final_dict = {col: group[col].iloc[0] for col in group_columns}
					final_dict['ruleData'] = rule_data
					return final_dict
				result_json = df.groupby(group_columns).apply(create_rule_data, group_columns).to_json(orient='records')
				allagents = json.loads(result_json)
			return tup,allagents
		except Exception as error:
			traceback.print_exc()
			error = traceback.format_exc()
			print("Error in get_all_agents: ", error)

	
	@staticmethod        
	def get_workgroup_rules(cursor,customer_id,wfmConfigId,workgroupIds,workgroup_rules_table,workgroup_table):
		workgroup_rules={}
		logger.info( f"querying db for workgroup rules ..." )
		workgroupIds = WFMHelper.list_to_tuple(workgroupIds)
		_query = f'''
				{'SELECT wfm_config_id as wfmConfigId,workgroup_id as workgroupId,rule_id as ruleId,'}
						{'rule_name as ruleName,rule_unit as ruleUnit,rule_type as ruleType,'}
						{'rule_value as ruleValue,rule_boundary as ruleBoundary,status,is_mandatory as isMandatory,'}
						{'updated_timestamp as updatedTimestamp,updated_by as updatedBy '}
				{'FROM'} {workgroup_rules_table}
				{'WHERE customer_id ='} {customer_id} 
						{'AND wfm_config_id ='} '{wfmConfigId}' 
						{'AND workgroup_id IN '} {workgroupIds} 
				{';'}'''
		logger.info( f"querying db for get_workgroup_rules... = {_query}" )	
		cursor.execute(_query)		
		result_get = cursor.fetchall()
		result_get = list(result_get)

		if len(result_get) > 0:
			df = pd.DataFrame(result_get, columns=['wfmConfigId','workgroupId', 'ruleId','ruleName','ruleUnit','ruleType', 'ruleValue','ruleBoundary','status','isMandatory', 'updatedTimestamp','updatedBy'])
			df['updatedTimestamp'] = pd.to_datetime(df['updatedTimestamp'], errors='coerce')
			df['updatedTimestamp'] = df['updatedTimestamp'].dt.strftime('%m/%d/%Y')
			df['workgroupId']=pd.to_numeric(df['workgroupId'], errors='coerce').astype(pd.Int64Dtype())
			df['ruleId']=pd.to_numeric(df['ruleId'], errors='coerce').astype(pd.Int64Dtype())
			workgroup_rules = df.to_json(orient='records')
			workgroup_rules = json.loads(workgroup_rules)
	
		return workgroup_rules		
		
	@staticmethod
	def get_forecast_details(cursor,customer_id,wfmConfigId,staffingrequestId,forecast_details_table,forecast_request_table, forecast_quantile,algo_input):		
		
		forecast_details={}
		interval_duration = int(algo_input['wfmConfig']['interval'][:-1])
		_query = f"""
				{'SELECT distinct fd.wfm_config_id,fd.staffing_request_id,fd.config_id,fr.start_date,fr.end_date,fd.target_timestamp,'}
				{'		fd.target_timestamp as targetStartTime,fd.target_timestamp  + interval'} '{interval_duration}'
						'{'minutes'}' {'as targetEndTime, fd.channel,fd.forecast_type,sum(fd.avg_handle_time) as avg_handle_time,'}
				{'		sum(fd.calls_answered) as calls_answered,sum(fd.agents_reqd) as agents_reqd,sum(fd.agents_reqd_no_shrinkage) as agents_reqd_no_shrinkage,'}
				{'		sum(fd.avg_speed_to_answer) as avg_speed_to_answer,max(fd.service_level),'}
				{'		sum(fd.occupancy),fd.created_timestamp,fd.created_by,fd.updated_timestamp,fd.updated_by'}
				{'FROM'} {forecast_details_table} {'AS fd'}
				{'LEFT JOIN'} {forecast_request_table} {'AS fr'}
						{'ON fd.staffing_request_id = fr.staffing_request_id'}
				{'group by fd.customer_id, fd.wfm_config_id, fd.staffing_request_id,fd.config_id,fr.start_date,fr.end_date,fd.target_timestamp,'}
				{'targetStartTime, targetEndTime, fd.channel,fd.forecast_type,'}
				{'fd.created_timestamp,fd.created_by,fd.updated_timestamp,fd.updated_by'}
				{'having fd.customer_id ='} '{customer_id}'
				{'	AND fd.wfm_config_id ='} '{wfmConfigId}'
				{'	AND fd.staffing_request_id ='} '{staffingrequestId}'
				{'ORDER BY fd.target_timestamp, fd.forecast_type'}
				{';'}
				"""
		logger.info( f"querying db for forecast... = {_query}" )		
		cursor.execute(_query)		
		columns = list(cursor.description)
		result_get = cursor.fetchall()
		result_get = list(result_get)
		if len(result_get) > 0:
			df = pd.DataFrame(result_get, columns=['wfmConfigId', 'staffingRequestId', 'configId','startDate','endDate','targetTimestamp','targetStartTime','targetEndTime','channel'
								,'forecast_type','avg_handle_time','calls_answered','agents_reqd','agents_reqd_no_shrinkage','avg_speed_to_answer','serviceLevel', 'occupancy', 'createdTimestamp', 'createBy', 'updatedTimestamp', 'updatedBy'])
			df['startDate'] = pd.to_datetime(df['startDate'], errors='coerce')
			df['startDate'] = df['startDate'].dt.strftime('%m/%d/%Y')
			df['endDate'] = pd.to_datetime(df['endDate'], errors='coerce')
			df['endDate'] = df['endDate'].dt.strftime('%m/%d/%Y')
			df['targetDateTimestamp']= pd.to_datetime(df['targetTimestamp'], errors='coerce').dt.strftime('%m/%d/%Y %H:%M:%S')
			df['targetStartTime'] = pd.to_datetime(df['targetStartTime'], errors='coerce').dt.strftime('%m/%d/%Y %H:%M:%S')
			df['targetEndTime'] = pd.to_datetime(df['targetEndTime'], errors='coerce').dt.strftime('%m/%d/%Y %H:%M:%S')
			df['createdTimestamp'] = pd.to_datetime(df['createdTimestamp'], errors='coerce')
			df['createdTimestamp'] = df['createdTimestamp'].dt.strftime('%m/%d/%Y')
			df['updatedTimestamp'] = pd.to_datetime(df['updatedTimestamp'], errors='coerce')
			df['updatedTimestamp'] = df['updatedTimestamp'].dt.strftime('%m/%d/%Y')
			df['staffingRequestId']=pd.to_numeric(df['staffingRequestId'], errors='coerce').astype(pd.Int64Dtype())
			forecast_details = df.to_json(orient='records')
			forecast_details = json.loads(forecast_details)

		return forecast_details

	@staticmethod    
	def get_workplan_details(cursor,customer_id,wfmConfigId,workplanIds,schedule_request_id,shiftProfile_table,workplan_table,shiftdaysTable,shift_task_table,task_table,workgroup_table,schedule_request_workgroup_table):
		logger.info( f"querying db for workplan..." )
		work_plan_details={}
		_query = f"""
				{'SELECT wkpl.wfm_config_id as wfmConfigId,wg.workgroup_id AS workgroupId ,wkpl.workplan_id as workplanId,'}
							{'wkpl.workplan_name as workplanName, wkpl.work_plan_description as workplanDescription,wkpl.status as status,wkpl.updated_timestamp as updatedTimestamp,wkpl.updated_by as updatedBy,'}
							{'sp.shift_profile_id as shiftProfileId, sp.shift_name as shiftName, sp.shift_description as shiftDescription,'}
							{'sd.shift_day_id as shiftDayId, sd.shift_day as shiftDay, sd.shift_length as shiftLength, sd.absolute_start_time as absoluteStartTime, sd.absolute_end_time as absoluteEndTime,'}
							{'sd2t.task_id as taskId,sd2t.shiftdays2tasks_id as shiftdays2tasksId,'}
							{'sd2t.window_start_time as windowStartTime,sd2t.window_end_time as windowEndTime,tk.task_name as taskName, tk.task_length as taskLength, tk.category_name as taskCategory, tk.is_default as isDefault'}
				{'FROM'} {workplan_table} {'AS wkpl'}
				{'LEFT JOIN'} {shiftProfile_table} {'AS sp '}
							{'ON'} {'wkpl.workplan_id ='} {'sp.workplan_id'}
				{'LEFT JOIN'} {shiftdaysTable} {'AS sd '}
							{'ON'} {'sp.shift_profile_id ='} {'sd.shift_profile_id'}
				{'LEFT JOIN'} {shift_task_table} {'AS sd2t '}
							{'ON'} {'sd.shift_day_id ='} {'sd2t.shift_day_id'}
				{'LEFT JOIN'} {task_table} {'AS tk '}
							{'ON sd2t.wfm_config_id = tk.wfm_config_id '}
							{'AND sd2t.task_id = tk.task_id'}
				{'LEFT JOIN'} {workgroup_table} {'AS wg'}
							{'ON wg.workplan_id=wkpl.workplan_id'}
				{'LEFT JOIN'} {schedule_request_workgroup_table} {'AS srwg'}
							{'ON wg.workgroup_id=srwg.workgroup_id'}
				{'WHERE wkpl.customer_id ='} {customer_id} 
							{'AND wkpl.wfm_config_id ='} '{wfmConfigId}' 							
							{'AND wkpl.workplan_id IN'} {workplanIds}
				{';'}"""
		logger.info( f"querying db for get_workplan_details... = {_query}" )
		cursor.execute(_query)		
		columns = list(cursor.description)
		result_get = cursor.fetchall()
		result_get = list(result_get)
		if len(result_get) > 0:
			df = pd.DataFrame(result_get, columns=['wfmConfigId','workgroupId', 'workplanId', 'workplanName','workplanDescription','status','updatedTimestamp','updatedBy',
			'shiftProfileId','shiftName','shiftDescription','shiftDayId','shiftDay','shiftLength','absoluteStartTime','absoluteEndTime','taskId','shiftdays2tasksId',
			'windowStartTime','windowEndTime','taskName', 'taskLength', 'taskCategory', 'isDefault'])
			df['updatedTimestamp'] = pd.to_datetime(df['updatedTimestamp'], errors='coerce')
			df['updatedTimestamp'] = df['updatedTimestamp'].dt.strftime('%m/%d/%Y')
			df['workgroupId']=pd.to_numeric(df['workgroupId'], errors='coerce').astype(pd.Int64Dtype())
			df['workplanId']=pd.to_numeric(df['workplanId'], errors='coerce').astype(pd.Int64Dtype())
			df['shiftProfileId']=pd.to_numeric(df['shiftProfileId'], errors='coerce').astype(pd.Int64Dtype())
			df['shiftDayId']=pd.to_numeric(df['shiftDayId'], errors='coerce').astype(pd.Int64Dtype())
			df['taskId']=pd.to_numeric(df['taskId'], errors='coerce').astype(pd.Int64Dtype())
			df['shiftdays2tasksId']=pd.to_numeric(df['shiftdays2tasksId'], errors='coerce').astype(pd.Int64Dtype())

			new_df=df.groupby(['wfmConfigId', 'workplanId', 'workplanName','workplanDescription','status','updatedTimestamp','updatedBy',
			'shiftProfileId','shiftName','shiftDescription','shiftDayId','shiftDay','shiftLength','absoluteStartTime','absoluteEndTime','taskId','shiftdays2tasksId',
			'windowStartTime','windowEndTime','taskName', 'taskLength', 'taskCategory', 'isDefault'],dropna=False)['workgroupId'].apply(list).reset_index(name="workgroupId")
			
			work_plan_details= new_df.to_json(orient='records')
			work_plan_details = json.loads(work_plan_details)
		
		return work_plan_details

	@staticmethod
	def get_task_details(cursor,task_table,task_category_table,customer_id, wfmConfigId):
		logger.info( f"querying db for task ..." )

		task_details={}
		_query = f"""{'SELECT tsk.wfm_config_id as wfmConfigId, tsk.task_id as taskId,'}
							{'tsk.task_name as taskName,tsk.task_description as taskDescription,tsk.task_length as taskLength, tsk.category_id as categoryId,'}
							{ 'tskcg.is_available_interaction as isAvailableInteraction, tsk.category_name as categoryName,'}
							{'tsk.color_code as colorCode, tsk.is_paid as isPaid, tsk.created_timestamp as createdTimestamp, tsk.created_by as createdBy,'}
							{'tsk.updated_timestamp as updatedTimestamp, tsk.updated_by as updatedBy,tsk.is_fixed as isFixed, tsk.is_default as isDefault '}
					 {'FROM '} {task_table} {'AS tsk '}
					 {'JOIN'} {task_category_table} {' AS tskcg '}
					 		{'ON  tsk.category_id = tskcg.category_id'} 
					 {'WHERE customer_id ='} {customer_id} 
					 		{'AND wfm_config_id ='} '{wfmConfigId}' 
					 {';'}""" 
		logger.info( f"querying db for get_task_details... = {_query}" )	
		cursor.execute(_query)		
		columns = list(cursor.description)
		result_get = cursor.fetchall()
		result_get = list(result_get)
		if len(result_get) > 0:
			df = pd.DataFrame(result_get, columns=['wfmConfigId', 'taskId', 'taskName', 'taskDescription',
								'taskLength', 'categoryId', 'isAvailableInteraction','categoryName','colorCode', 'isPaid', 'createdTimestamp', 'createdBy', 'updatedTimestamp', 'updatedBy','isFixed', 'isDefault'])
			df['createdTimestamp'] = pd.to_datetime(df['createdTimestamp'], errors='coerce')
			df['createdTimestamp'] = df['createdTimestamp'].dt.strftime('%m/%d/%Y')
			df['updatedTimestamp'] = pd.to_datetime(df['updatedTimestamp'], errors='coerce')
			df['updatedTimestamp'] = df['updatedTimestamp'].dt.strftime('%m/%d/%Y') 
			df['taskId']=pd.to_numeric(df['taskId'], errors='coerce').astype(pd.Int64Dtype())
			df['categoryId']=pd.to_numeric(df['categoryId'], errors='coerce').astype(pd.Int64Dtype())
			task_details= df.to_json(orient='records')
			task_details = json.loads(task_details)
		return task_details
	
	# pto agents task info
	@staticmethod
	def get_timeoff_task_details(cursor,timeoff_status_table,timeoff_request_table,task_table,customer_id, wfmConfigId,user_id_tuple_list,start_timestamp,end_timestamp):
		logger.info( f"querying db for timeoff task ..." )

		timeoff_task_object={}
		current_dir = os.path.dirname(os.path.abspath(__file__)) 
		time_off_task_query = WFMHelper.get_sql_from_file(current_dir, 'wfm_time_off_task.sql')
		start_timestamp =str(datetime.strptime(str(start_timestamp), '%m/%d/%Y').strftime('%Y-%m-%d'))
		end_timestamp = str(datetime.strptime(str(end_timestamp), '%m/%d/%Y').strftime('%Y-%m-%d'))
		#format time off task query
		time_off_task_query =time_off_task_query.replace("&timeoff_request_table",str(timeoff_request_table))
		time_off_task_query =time_off_task_query.replace("&timeoff_status_table",str(timeoff_status_table))
		time_off_task_query =time_off_task_query.replace("&task_table",str(task_table))
		time_off_task_query=time_off_task_query.replace("&customer_id",str(customer_id))
		time_off_task_query=time_off_task_query.replace("&wfm_config_id",f"'{wfmConfigId}'")
		time_off_task_query=time_off_task_query.replace("&agent_id",str(user_id_tuple_list))
		time_off_task_query=time_off_task_query.replace("&start_timestamp",f"'{start_timestamp}'")
		time_off_task_query=time_off_task_query.replace("&end_timestamp",f"'{end_timestamp}'")

		logger.info( f"querying db for get_timeoff_task_details... = {time_off_task_query}" )	
		cursor.execute(time_off_task_query)
		
		columns = list(cursor.description)
		result_get = cursor.fetchall()
		result_get = list(result_get)

		if len(result_get) > 0:
			timeoff_task_list_df = pd.DataFrame(result_get, columns=['customerId', 'wfmConfigId', 'userId', 'taskId','startTimestamp', 'endTimestamp', 'timeoffStatusId','taskName'])
			
			timeoff_task_df=pd.DataFrame(timeoff_task_list_df, columns=['userId', 'taskId','startTimestamp','endTimestamp'])
			timeoff_task_df['startTimestamp'] = pd.to_datetime(timeoff_task_df['startTimestamp'], errors='coerce')
			timeoff_task_df['startTimestamp'] = timeoff_task_df['startTimestamp'].dt.strftime("%Y-%m-%d %H:%M:%S")
			timeoff_task_df['endTimestamp'] = pd.to_datetime(timeoff_task_df['endTimestamp'], errors='coerce')
			timeoff_task_df['endTimestamp'] = timeoff_task_df['endTimestamp'].dt.strftime("%Y-%m-%d %H:%M:%S")
			timeoff_task_df['taskId']=pd.to_numeric(timeoff_task_df['taskId'], errors='coerce').astype(pd.Int64Dtype())
			timeoff_task_df['timeoffStatusId']=pd.to_numeric(timeoff_task_df['timeoffStatusId'], errors='coerce').astype(pd.Int64Dtype())
			
			timeoff_task_list= timeoff_task_df.to_json(orient='records')
			timeoff_task_list = json.loads(timeoff_task_list)
			user_id_list=timeoff_task_list_df.groupby(timeoff_task_list_df["userId"])
			user_id_list=user_id_list["userId"].transform(lambda x: ', '.join(x)).tolist()

			for user_id in list(user_id_list):
				agents_timeoff_task = list(filter(lambda timeoff_task: timeoff_task['userId'] == user_id, timeoff_task_list))
				timeoff_task_object[user_id]=[]
				timeoff_task_object[user_id].extend(agents_timeoff_task)
		return timeoff_task_object
	
	@staticmethod
	def update_schedule_request(cursor,event, context, email_id, status, message = None):
		global schedule_input_validation_message
		message_list = event.get('message_list')
		if message_list is not None:
			for item in message_list:
				if schedule_input_validation_message == '':
					schedule_input_validation_message = str(item)
				else:
					schedule_input_validation_message+= " " +  str(item)
		algorithm_output_status = event.get('algorithm_output_status')
		if algorithm_output_status is None:
			algorithm_output_status=''
		scheduleRequest_table = WFMConstant.SCHEDULE_REQUEST_TABLE
		if status =='generated':
			publish_version=0
		else:
			publish_version = None
		# if status=="failed" and message is None:			
		message = schedule_input_validation_message
		schedule_request = {                
            "status":status,
	    	"message":message[:400],
            "updated_timestamp": event['created_timestamp'],
            "updated_by":email_id,
            "algorithm_output_status":str(algorithm_output_status),
			"publish_version":publish_version,             
            "schedule_request_id":int(event['scheduleRequestId'])
        }
		tuple_dict = (v for k, v in schedule_request.items())
		record_to_update = tuple(tuple_dict)
		
		query = f'''Update 
        {scheduleRequest_table}
		set status=%s,
		message=%s,
		updated_timestamp=%s,
		updated_by=%s,
		algorithm_output_status=%s,
		publish_version=%s
		where schedule_request_id=%s
		'''  
		logger.info( f"querying db for schedule_request... = {schedule_request}" )	
		logger.info( f"querying db for update_schedule_request... = {query}" )	
		res_update = cursor.execute(query, record_to_update)
		ScheduleHelper.send_schedule_email(status, context, email_id, event)

	def send_schedule_email(status, context, email_id, event):
		logger.info( f"sending schedule email..." )

		customer_id = event['customerId']
		wfmConfigId = event['wfmConfigId']
		dynamodb_configTable = WFMConstant.WFM_CONFIG_TABLE
		statement = f"{'SELECT customerId, wfmConfigId, notificationSettings FROM'} {dynamodb_configTable} {'WHERE customerId='} '{customer_id}' {'and wfmConfigId = '}'{wfmConfigId}' {'and status='} '{'enabled'}';"    
		ddbresponse = AWSDynamoDBHelper.getAllRecordsWithStatement(statement)
		ddbreturn = []
		for i in range(len(ddbresponse)): 
			item = WFMHelper.from_dynamodb_to_json(ddbresponse[i])
			ddbreturn.append(item)
		if len(ddbreturn)>0:
			resp=ddbreturn[0]
			notificationSettings = resp.get('notificationSettings')
			if notificationSettings is not None:
				workplanner = notificationSettings.get('workplanner')
				if workplanner is not None:
					schedule = workplanner.get('schedule')
					if schedule is not None:
						if schedule == True:
							if status =='generated':
								ScheduleHelper.send_email("success", context, email_id, event)	 
							else:
								ScheduleHelper.send_email("failed", context, email_id, event)


	@staticmethod
	def insert_schedule_to_tables(con, cursor,input):
		logger.info( f"inserting data to schedule ..." )

		schedule = WFMConstant.SCHEDULE_TABLE
		schedulegenerated = WFMConstant.SCHEDULE_GENERATED_TABLE
		scheduleSnapshot = WFMConstant.SCHEDULE_SNAPSHOT_TABLE
		_delete_query = f'''{'DELETE FROM '} {schedule} {'where schedule_request_id = '} {int(input['scheduleRequestId'])}'''
		logger.info( f"querying db for insert_schedule_to_tables... = {_delete_query}" )
		cursor.execute(_delete_query)
		_delete_query = f'''{'DELETE FROM '} {scheduleSnapshot} {'where schedule_request_id = '} {int(input['scheduleRequestId'])}'''
		logger.info( f"querying db for insert_schedule_to_tables... = {_delete_query}" )
		cursor.execute(_delete_query)
		config_duration = int(input['wfmConfig']['interval'][:-1])
		min_interval = input.get('min_interval')
		interval_duration = None
		if min_interval is None:
			interval_duration = int(config_duration)
		else:
			interval_duration = int(min_interval)
		_query = f"""
			{'with all_data as ('}
			{'		select *,'}
			{'		row_number()over(partition by agent_id,task_id order by start_timestamp) rn '}
			{'		from '} {schedulegenerated} {'where customer_id = '} {int(input['customerId'])} 
			{'      and wfm_config_id = '} '{input['wfmConfigId']}' {' and schedule_request_id = '} {int(input['scheduleRequestId'])}
			{'		and task_id IS NOT NULL'}
			{'	), '}
			{'	gettempdate as ('}
			{'		select *,'}
			{'		start_timestamp - ((rn-1)* Interval '}' {interval_duration} {' Minutes'}' {') tmp_date'}
			{'		from all_data'}
			{'	), '}
			{'	seqdata as ('}
			{'		select customer_id, wfm_config_id, schedule_request_id, workgroup_id, agent_id, task_id, '}
			{'		min(start_timestamp) as start_timestamp, max(end_timestamp) as end_timestamp, '}
			{'		created_timestamp, created_by, updated_timestamp, updated_by, schedule_generate_tracker_id'}
			{'		from gettempdate'}
			{'		group by customer_id, wfm_config_id, schedule_request_id, workgroup_id, agent_id, task_id, tmp_date, created_timestamp,'}
			{'		created_by, updated_timestamp, updated_by,schedule_generate_tracker_id'}
			{'		order by 3'}
			{'	), '}
			{'	getallrecords as('}
			{'		select customer_id, wfm_config_id, schedule_request_id, workgroup_id, agent_id, task_id, start_timestamp,'}
			{'		end_timestamp, extract(epoch from (end_timestamp-start_timestamp)) as task_length,'}
			{'		created_timestamp, created_by, updated_timestamp, updated_by, schedule_generate_tracker_id from seqdata'}
			{'	), '}
			{'  insertToSchedule as ('}
			{'		insert into '} {schedule}
			{'		(customer_id, wfm_config_id, schedule_request_id, workgroup_id, agent_id, '}
			{'		task_id, start_timestamp, end_timestamp, task_length, created_timestamp, created_by,'}
			{'		updated_timestamp, updated_by, schedule_generate_tracker_id,schedule_date,schedule_day)'}
			{'		select customer_id, wfm_config_id, schedule_request_id, workgroup_id, agent_id,'}
			{'  	task_id, start_timestamp, end_timestamp, task_length, created_timestamp, created_by, '}
			{'  	updated_timestamp, updated_by, schedule_generate_tracker_id,DATE(start_timestamp),TO_CHAR(start_timestamp, '} '{'DY'}' {') from getallrecords RETURNING *'}
			{') '}
			{'		insert into '} {scheduleSnapshot}
			{'		(customer_id, wfm_config_id, schedule_id, schedule_request_id, workgroup_id, agent_id, '}
			{'		task_id, start_timestamp, end_timestamp, task_length, created_timestamp, created_by,'}
			{'		updated_timestamp, updated_by, version, schedule_generate_tracker_id,schedule_date,schedule_day)'}
			{'		select customer_id, wfm_config_id, schedule_id, schedule_request_id, workgroup_id, agent_id,'}
			{'  	task_id, start_timestamp, end_timestamp, task_length, created_timestamp, created_by, '}
			{'  	updated_timestamp, updated_by, '} {'0'} {'::INT as version, schedule_generate_tracker_id,DATE(start_timestamp),TO_CHAR(start_timestamp, '} '{'DY'}' {') from insertToSchedule'}	
		"""
		logger.info( f"querying db for insert_schedule_to_tables... = {_query}" )
		cursor.execute(_query)
		con.commit()
		res_update = cursor.rowcount
		return res_update

	@staticmethod
	def insert_schedule_generated(con, cursor,schedule_records):
		logger.info( f"inserting the generated schedule into the db..." )

		tuple_records = None		
		schedule_generated = WFMConstant.SCHEDULE_GENERATED_TABLE	
		for i in range(len(schedule_records)):
			record = schedule_records[i]
			tuple_dict = (v for k, v in record.items())
			record_to_insert = str(tuple(tuple_dict))			
			if tuple_records == None:				
				tuple_records = record_to_insert
			else:
				tuple_records += "," + record_to_insert
		tuple_records = tuple_records.replace("'nullif(, )::integer'", "nullif('', '')::integer")
		insert_query = f"""{'INSERT INTO '} {schedule_generated} 
		{'(customer_id, wfm_config_id, schedule_request_id, workgroup_id, agent_id, task_id, start_timestamp, end_timestamp, task_length, procedure_name, created_timestamp, created_by, updated_timestamp, updated_by,schedule_generate_tracker_id)'}
		{'VALUES '} {tuple_records};"""
		logger.info( f"querying db for insert_schedule_generated...insert_query...." )
		cursor.execute(insert_query)
		con.commit()
		res_update = cursor.rowcount

	@staticmethod
	def delete_schedule_generated(con, cursor, event):	
		schedulegenerated_table = WFMConstant.SCHEDULE_GENERATED_TABLE
		schedule = WFMConstant.SCHEDULE_TABLE
		delete_query = f"""
			{'DELETE FROM '}{schedulegenerated_table}
			{'WHERE customer_id = '} {event['customerId']}
				{'AND wfm_config_id = '} '{event['wfmConfigId']}'
				{'AND schedule_request_id = '} {event['scheduleRequestId']}
		"""
		delete_query2 = f"""
			{'DELETE FROM '}{schedule}
			{'WHERE customer_id = '} {event['customerId']}
				{'AND wfm_config_id = '} '{event['wfmConfigId']}'
				{'AND schedule_request_id = '} {event['scheduleRequestId']}
		"""
		logger.info( f"querying db for delete_schedule_generated... = {delete_query}" )
		logger.info( f"querying db for delete_schedule_generated... = {delete_query2}" )
		cursor.execute(delete_query)
		cursor.execute(delete_query2)
		con.commit()
		res_update = cursor.rowcount
	
	@staticmethod
	def save_schedule(event, schedule_generate_tracker_id, my_algo_setup, pluginVersionName,workgroupIds,
			context, email_id, schedule = None) :
		logger.info( f"inserting the save schedule into the db..." )
	 				
		versionName = pluginVersionName
		customer_id = event['customerId']
		wfm_config_id = event['wfmConfigId']
		schedule_request_id = event['scheduleRequestId']
		schedule_records=[]
		currentTimestamp = event['created_timestamp']
		event['message_list'] = []
		message_list = event['message_list']
		for i in range(len(schedule)):
			item = schedule[i]
			date = item['date']
			all_agents_details = item['agent-tasks']
			shift_message_list = item.get('shift_feasibility_explanation')
			if isinstance(shift_message_list, dict):
				if bool(shift_message_list):
					for key, value in shift_message_list.items():
						if key not in message_key_list:
							message_key_list.append(key)
							if value not in message_list:
								message_list.append(value)
			if isinstance(shift_message_list, list):
				for m in shift_message_list:
					if m not in message_list:
						message_list.append(m)
			for j in range(len(all_agents_details)):
				agents_details = all_agents_details[j]
				agent_id = agents_details['agentId']
				# selecting 1st workgroup
				workgroup_id=None
				if agents_details.get("workgroupId") is not None:
					workgroup_id = agents_details.get('workgroupId')
				else:
					workgroup_id = workgroupIds[0]		
				#workgroup_id = workgroupIds[0]
				day_delta = 0
				task_list = agents_details['tasks']
				for task in task_list:
					task_interval = task['interval']
					task_id = task['taskId']

					
					task_start_time = task_interval.split('-')[0]
					task_end_time = task_interval.split('-')[1]	
					
					task_start_time_format = datetime.strptime(task_start_time, '%H:%M')
					task_end_time_format = datetime.strptime(task_end_time, '%H:%M')
					
					task_start_timestamp = datetime.strptime(date, '%Y-%m-%d')+ timedelta(days=day_delta)
					
					task_end_timestamp = task_start_timestamp 

					if(task_start_time_format > task_end_time_format):
						day_delta = 1
						task_end_timestamp = task_start_timestamp + timedelta(days=day_delta)					
										
					
					task_start_timestamp = task_start_timestamp.replace(hour = int(task_start_time.split(':')[0]), minute = int(task_start_time.split(':')[1]))    
					task_end_timestamp = task_end_timestamp.replace(hour = int(task_end_time.split(':')[0]), minute = int(task_end_time.split(':')[1]))    
					task_length = str(int(int((task_end_timestamp-task_start_timestamp).total_seconds())/60))
					schedule_record={
						"customer_id":int(customer_id),
						"wfm_config_id":str(wfm_config_id),                    
						"schedule_request_id":int(schedule_request_id),
						"workgroup_id":int(workgroup_id),                    
						"agent_id":str(agent_id),
						"task_id":int(task_id) if task_id else 'nullif('', '')::integer',
						"start_timestamp":str(task_start_timestamp.isoformat()),
						"end_timestamp":str(task_end_timestamp.isoformat()),
						"task_length":int(task_length),
						"procedure_name": versionName,
						"created_timestamp":currentTimestamp,
						"created_by":email_id,
						"updated_timestamp":currentTimestamp,
						"updated_by":email_id,	
						"schedule_generate_tracker_id":schedule_generate_tracker_id				
                	}
					schedule_records.append(schedule_record)		
		con = wr.postgresql.connect(secret_id =event['postgresSecretId'], timeout = 900)
		with con.cursor() as cursor:
			ScheduleHelper.delete_schedule_generated(con, cursor, event)
			print('delete schedule generated successfull')
			if len(schedule_records) > 0:
				ScheduleHelper.insert_schedule_generated(con, cursor,schedule_records) 
				print('insert into schedule generated successfull')
				ScheduleHelper.insert_schedule_to_tables(con, cursor,event) 
				print('insert into schedule view successfully')
			ScheduleHelper.update_schedule_request(cursor,event, context, email_id,'generated')			
			print('schedule request updtaed successfully')
		con.commit()
		con.close()

	@staticmethod
	def send_email( message, context, email_id , event):
		if message=="success":
			template_html_body_sample, email_subject = WFMHelper.getEmailTemplateBody(
				'schedule_success' )
		else:
			template_html_body_sample, email_subject = WFMHelper.getEmailTemplateBody(
				'schedule_failed')
		template_html_body = template_html_body_sample  
		soup = BeautifulSoup(template_html_body, 'html.parser')
		href_tag=soup.find('a',attrs={'href': re.compile("^https://wfm.dev.successkpi.net/")})
		href_tag['href'] = (str(str(event['uiUrl'])+"wfm/schedules/"+str(event["scheduleRequestId"])+"?start="+str(datetime.strptime(str(event["scheduleStartDate"]), '%m/%d/%Y').strftime('%Y-%m-%d'))+"&end="+str(datetime.strptime(str(event["scheduleEndDate"]), '%m/%d/%Y').strftime('%Y-%m-%d')))) 
		to_addresses = email_id
		source_email = event['source_email'] 		
		text_body = None                     
		awsAccountID = event['awsAccountID']
		region = event['region']
		WFMHelper.send_email_to_SQS_queue( awsAccountID, region, to_addresses, source_email, email_subject, text_body, soup)  

	@staticmethod
	def saveInput(event,data,scheduleLogPath,type):
		s3DataBucket = event['s3DataBucket']		
		scheduleLogPath += type+'.json'			
		if data is not None :			
			AWSS3Helper.SaveFileIntoS3(s3DataBucket,scheduleLogPath,json.dumps(data, cls=DecimalEncoder))		
		else:
			logger.info( f"None can not be saved in file ")			
			logger.info( f"none for type... = {type}" )	

	@staticmethod
	def validation(record,validation_type):
		logger.info( f"inserting the save validation into the db..." )
		global schedule_input_validation
		global schedule_input_validation_message
		global validation_failed_list
		if validation_type =='workgroupId':
			workgroupDetails = record
			for item in workgroupDetails:
				if item['workgroupAgentCount'] is None or  item['workgroupAgentCount']==0:
					validation_failed_list.append('Agents in Workgroup')
					schedule_input_validation = False
					return False
				
				# if item['workgroupId'] is None or item['workgroupId']  == 0:
				# 	validation_failed_list.append('Workgroup')
				# 	schedule_input_validation = False
				# 	return False
			return True
		
		if validation_type == 'allagents':
			allagents = record			
			if allagents is None or len(allagents) == 0:
				validation_failed_list.append('Agents')
				schedule_input_validation = False
				return False
			return True
		if validation_type == 'staffingrequestId':
			staffingrequestId = record
			if staffingrequestId is None or staffingrequestId == '':
				validation_failed_list.append('Forecast record')
				schedule_input_validation = False
				return False
			return True
		if validation_type == 'workplanId':
			workplanId = record
			if workplanId is None or workplanId == '' or len(workplanId) == 0:				
				validation_failed_list.append('Workplan details')
				schedule_input_validation = False
				return False
			else:
				try:
					workplanId_tup = ast.literal_eval(workplanId)
					if (isinstance(workplanId_tup,int))==False:						
						workplanId_list = list(workplanId_tup)						
						for item in workplanId_list:							
							int_item = int(item)					
				except:
					validation_failed_list.append('Workplan details')
					schedule_input_validation = False
					return False
			return True
		if validation_type == 'workplan':
			workplan = record
			if workplan is None or len(workplan) == 0:
				validation_failed_list.append('Shifts')
				schedule_input_validation = False
				return False			
			return True
		if validation_type == 'taskdetails':
			taskdetails = record
			if taskdetails is None or len(taskdetails) == 0:
				validation_failed_list.append('Tasks')
				schedule_input_validation = False
				return False			
			return True
		if validation_type == 'forecast':
			forecastdetails = record
			if forecastdetails is None or len(forecastdetails) == 0:
				validation_failed_list.append('Forecast')
				schedule_input_validation = False
				return False
			return True
		# if type == 'rules':
		# 	rulesdetails = record
		# 	if rulesdetails is None or len(rulesdetails) == 0:
		# 		validation_failed_list.append('Workgroup Rules')
		# 		schedule_input_validation = False
		# 		return False
		# 	mandatory_rule_exist = False
		# 	for rule in rulesdetails:
		# 		if rule['ruleName'] == 'staff required':
		# 			mandatory_rule_exist = True
		# 			break
		# 	if mandatory_rule_exist == False:
		# 		schedule_input_validation = False
		# 		validation_failed_list.append('Minimum Staff Required Rule')				
		# 	return mandatory_rule_exist			
			

	def execute_insert_schedule_generate_tracker(con,cursor,event):
		''' insert data into schedule generate tracker table'''
		logger.info( f"inserting the schedule generate tracker into the db..." )
		try:
			schedulegeneratetracker_table=WFMConstant.SCHEDULE_GENERATE_TRACKER_TABLE
			created_timestamp = event['created_timestamp']
			updated_timestamp= created_timestamp
			if 'email' in event:
				created_by = event.get('email')
			else:
				created_by = 'SYSTEM'
			updated_by=created_by
			schedule_generate_request_data=(
				int(event['scheduleRequestId']),
				int(event['pluginId']),
				int(event['version']), 
				event['pluginName'], 
				"active","","",
				created_timestamp,
				created_by,
				updated_timestamp,
				updated_by
			)
			_query = f'''{'INSERT INTO '} {schedulegeneratetracker_table}
						{' (schedule_request_id, plugin_id, version,plugin_name,status,algorithm_output_status,comments,created_timestamp,created_by,updated_timestamp,updated_by) VALUES '} 
						{schedule_generate_request_data} 
						{' RETURNING schedule_generate_tracker_id'}'''
			logger.info( f"querying db for execute_insert_schedule_generate_tracker... = {_query}" )
			cursor.execute(_query)
			schedule_generate_tracker_id = cursor.fetchone()[0]
			con.commit()
			return schedule_generate_tracker_id
		except Exception as e:
			traceback.print_exc()
			error = traceback.format_exc()
			print("Errors", error)
			return		
			
	def execute_workplansnap_shot_data(con,cursor,event,schedule_generate_tracker_id,workgroupIds):
		logger.info( f"inserting the workplan snapshot into the db..." )
		workgroupIds = WFMHelper.list_to_tuple(workgroupIds)
		workplansnapshot_table = WFMConstant.WORKPLAN_SNAPSHOT_TABLE
		schedule_request_table = WFMConstant.SCHEDULE_REQUEST_TABLE
		workgroup_table = WFMConstant.WORKGROUP_TABLE
		workplan_table = WFMConstant.WORKPLAN_TABLE
		shiftprofiles_table = WFMConstant.SHIFT_PROFILE_TABLE
		shiftdays_table = WFMConstant.SHIFT_DAYS_TABLE
		workgroup_snapshot_table = WFMConstant.WORKGROUP_SNAPSHOT_TABLE
		schedule_request_workgroup_table = WFMConstant.SCHEDULE_REQUEST_WORKGROUP_TABLE
		customer_id = event['customerId']
		wfmConfigId= event['wfmConfigId']
		schedule_request_id = event['scheduleRequestId']
		
		
		try:
			_delete_query_workplan_snapshot=f'''
							{'DELETE FROM '} {workplansnapshot_table} 
						    {'WHERE customer_id='}{customer_id}
								{'AND wfm_config_id='}'{wfmConfigId}' 
								{'AND schedule_request_id='} {schedule_request_id}
							{';'}'''
			logger.info( f"querying db for execute_workplansnap_shot_data... = {_delete_query_workplan_snapshot}" )
			_delete_query_workplan_snapshot_output=cursor.execute(_delete_query_workplan_snapshot)

			_delete_query_workgroup_snapshot=f'''
							{'DELETE FROM '} {workgroup_snapshot_table} 
						    {'WHERE customer_id='}{customer_id}
								{'AND wfm_config_id='}'{wfmConfigId}' 
								{'AND schedule_request_id='} {schedule_request_id}
							{';'}'''
			logger.info( f"querying db for execute_workplansnap_shot_data... = {_delete_query_workgroup_snapshot}" )
			cursor.execute(_delete_query_workgroup_snapshot)
			
			insert_query_workgroup_snapshot= f''' 
						{'INSERT INTO '}{workgroup_snapshot_table} 
									{'(customer_id, wfm_config_id,schedule_request_id,'}
									{'workgroup_id,workgroup_name,workgroup_desc,severe_adherence_threshold,adherence_target,adherence_exception_threshold,'}
									{'created_timestamp,created_by,updated_timestamp,updated_by,'}
									{'schedule_generate_tracker_id,workplan_id,workplan_name)'}
						{'SELECT sr.customer_id,sr.wfm_config_id,sr.schedule_request_id,'}
									{'wg.workgroup_id,wg.workgroup_name,wg.workgroup_desc,wg.severe_adherence_threshold,wg.adherence_target,wg.adherence_exception_threshold,'}	
									{'sr.created_timestamp,sr.created_by,sr.updated_timestamp,sr.updated_by,'}
									{schedule_generate_tracker_id}{',wg.workplan_id,wp.workplan_name'}
						{'FROM'} {schedule_request_table} {' AS sr'}
								{'LEFT JOIN'} {schedule_request_workgroup_table} {' AS srwg '}
													{'ON srwg.customer_id=sr.customer_id '}
													{'AND sr.wfm_config_id=srwg.wfm_config_id'}
													{'AND sr.schedule_request_id=srwg.schedule_request_id'}
								{'LEFT JOIN'} {workgroup_table} {' AS wg '}
													{'ON srwg.customer_id=wg.customer_id '}
													{'AND srwg.wfm_config_id=wg.wfm_config_id'}
													{'AND srwg.workgroup_id = wg.workgroup_id'}
								{'LEFT JOIN'} {workplan_table} {' AS wp '}
													{'ON wg.customer_id=wp.customer_id '}
													{'AND wg.wfm_config_id=wp.wfm_config_id'}
													{'AND wg.workplan_id = wp.workplan_id '}
						{'WHERE wg.workgroup_id IN '} {workgroupIds}
								{'AND sr.customer_id='}{customer_id }
								{'AND sr.wfm_config_id='}'{wfmConfigId}'
								{'AND sr.schedule_request_id='} {schedule_request_id}
						{';'}
			 		'''
			logger.info( f"querying db for execute_workplansnap_shot_data... = {insert_query_workgroup_snapshot}" )
			_query_output_insert_workgroup_snapshot=cursor.execute(insert_query_workgroup_snapshot)
	   
			# insert_query_workplan_snapshot = f''' 
			# 			{'INSERT INTO '}{ workplansnapshot_table}  {'(customer_id, wfm_config_id, schedule_request_id,workplan_id,'}
			# 							{'workplan_name,work_plan_description,status,is_valid,'}
			# 							{'shift_profile_id,	shift_name,	shift_description,'}
			# 							{'shift_day_id,shift_day,shift_length, absolute_start_time,absolute_end_time,'}
			# 							{'created_timestamp,created_by,updated_timestamp,updated_by,'}
			# 							{'schedule_generate_tracker_id)'}
			# 			{'SELECT sr.customer_id,sr.wfm_config_id,sr.schedule_request_id,'}
			# 							{'wp.workplan_id,wp.workplan_name,wp.work_plan_description,wp.status,wp.is_valid,'}
			# 							{'sp.shift_profile_id,sp.shift_name,sp.shift_description,'}
			# 							{'sd.shift_day_id,sd.shift_day,sd.shift_length,sd.absolute_start_time,sd.absolute_end_time,'}
			# 							{'sr.created_timestamp,sr.created_by,sr.updated_timestamp,sr.updated_by,'}
			# 							{schedule_generate_tracker_id}
			# 			{'FROM'} {schedule_request_table}{' AS sr'}
			# 					{'LEFT JOIN'} {schedule_request_workgroup_table} {' AS srwg '}
			# 								{'ON srwg.customer_id=sr.customer_id '}
			# 								{'AND sr.wfm_config_id=srwg.wfm_config_id'}
			# 								{'AND sr.schedule_request_id=srwg.schedule_request_id'}
			# 					{'LEFT JOIN'} {workgroup_table} {' AS wg '}
			# 								{'ON srwg.customer_id=wg.customer_id '}
			# 								{'AND srwg.wfm_config_id=wg.wfm_config_id'}
			# 								{'AND srwg.workgroup_id = wg.workgroup_id'}
			# 					{'LEFT JOIN'} {workplan_table} {' AS wp '}
			# 								{'ON wp.customer_id=wg.customer_id '}
			# 								{'AND wp.wfm_config_id=wg.wfm_config_id'}
			# 								{'AND wg.workplan_id = wp.workplan_id '}
			# 					{'LEFT JOIN'} {shiftprofiles_table} {' AS sp '}
			# 								{'ON wp.workplan_id = sp.workplan_id '}
			# 								{'AND wp.customer_id=sp.customer_id '}
			# 								{'AND wp.wfm_config_id=sp.wfm_config_id'}
			# 					{'LEFT JOIN'} {shiftdays_table} {' AS sd '}
			# 								{'ON sp.shift_profile_id = sd.shift_profile_id '}
			# 								{'AND sp.customer_id=sd.customer_id '}
			# 								{'AND sp.wfm_config_id=sd.wfm_config_id'}		
			# 			{'WHERE sr.customer_id='}{customer_id} 
			# 					{'AND sr.wfm_config_id='}'{wfmConfigId}' 
			# 					{'AND sr.schedule_request_id='} {schedule_request_id}
			# 				'''
			insert_query_workplan_snapshot = f''' 
						{'INSERT INTO '}{ workplansnapshot_table}  {'(customer_id, wfm_config_id, schedule_request_id,workplan_id,'}
										{'workplan_name,work_plan_description,status,is_valid,'}
										{'shift_profile_id,	shift_name,	shift_description,'}
										{'shift_day_id,shift_day,shift_length, absolute_start_time,absolute_end_time,'}
										{'created_timestamp,created_by,updated_timestamp,updated_by,'}
										{'schedule_generate_tracker_id)'}
						{'SELECT DISTINCT sr.customer_id,sr.wfm_config_id,sr.schedule_request_id,'}
										{'wp.workplan_id,wp.workplan_name,wp.work_plan_description,wp.status,wp.is_valid,'}
										{'sp.shift_profile_id,sp.shift_name,sp.shift_description,'}
										{'sd.shift_day_id,sd.shift_day,sd.shift_length,sd.absolute_start_time,sd.absolute_end_time,'}
										{'sr.created_timestamp,sr.created_by,sr.updated_timestamp,sr.updated_by,'}
										{schedule_generate_tracker_id}
						{'FROM'} {schedule_request_table}{' AS sr'}								
								{'LEFT JOIN'} {workplan_table} {' AS wp '}
											{'ON wp.customer_id=sr.customer_id '}
											{'AND wp.wfm_config_id=sr.wfm_config_id'}											
								{'LEFT JOIN'} {shiftprofiles_table} {' AS sp '}
											{'ON wp.workplan_id = sp.workplan_id '}
											{'AND wp.customer_id=sp.customer_id '}
											{'AND wp.wfm_config_id=sp.wfm_config_id'}
								{'LEFT JOIN'} {shiftdays_table} {' AS sd '}
											{'ON sp.shift_profile_id = sd.shift_profile_id '}
											{'AND sp.customer_id=sd.customer_id '}
											{'AND sp.wfm_config_id=sd.wfm_config_id'}		
						{'WHERE sr.customer_id='}{customer_id} 
								{'AND sr.wfm_config_id='}'{wfmConfigId}' 
								{'AND sr.schedule_request_id='} {schedule_request_id}
								{'AND sp.shift_profile_id is not NULL'}
								{'AND sd.shift_day_id is not NULL'}
							'''
			logger.info( f"querying db for execute_workplansnap_shot_data... = {insert_query_workplan_snapshot}" )
			_query_output_insert_workplan_snapshot=cursor.execute(insert_query_workplan_snapshot)
		except Exception as e:
			traceback.print_exc()
			error = traceback.format_exc() 
			print("Error while inserting data to workplan snapshot table: %s", error)		
		finally:
			con.commit()	
			return 
		
	@staticmethod
	def execute_insert_schedule_adherance_staging(con,cursor,event):
		logger.info( f"inserting the schedule adherance staging into the db..." )
		try:
			
			res_get = ScheduleHelper.execute_get_schedule_task_category(con,cursor,event)
			
			task_category_ids = []
			if(len(res_get)>0):
				for items in res_get:
					task_category_id = items.get('taskCategoryId')
					if task_category_id not in task_category_ids:
						task_category_ids.append(task_category_id)
					
			ScheduleHelper.execute_delete_schedule_adherance_staging(con,cursor,event)
			ScheduleHelper.execute_insert_adherance_staging(con,cursor,event,task_category_ids)
		except Exception as e:
			traceback.print_exc()
			error = traceback.format_exc()
			print("Errors", error) 
			
	def execute_get_schedule_task_category(con,cursor,event):
		attributes = {}
		customer_id = event['customerId']
		wfmConfigId = event['wfmConfigId']
		schedule_request_id= int(event['scheduleRequestId'])
		
		scheduleRequest_table= WFMConstant.SCHEDULE_REQUEST_TABLE
		workgroup_adherance_table = WFMConstant.WORKGROUP_ADHERANCE_TABLE
		schedule_request_workgroup = WFMConstant.SCHEDULE_REQUEST_WORKGROUP_TABLE
		
		_query = f'''
			{'SELECT sr.customer_id as customerId, sr.wfm_config_id as wfmConfigId, sr.schedule_request_id as scheduleRequestId, '}
					{'wga.task_category_id as taskCategoryId, srwg.workgroup_id as workgroup'}	
			{'FROM'} {scheduleRequest_table} {'AS sr'}
			{'JOIN'} {schedule_request_workgroup} {'AS srwg '}
					{'ON srwg.schedule_request_id = sr.schedule_request_id'}
			{'JOIN'} {workgroup_adherance_table} {'AS wga '}
					{'ON srwg.workgroup_id = wga.workgroup_id'}
			{'WHERE sr.customer_id ='} {customer_id} 
					{'AND sr.schedule_request_id ='} {schedule_request_id} 
					{'AND sr.wfm_config_id ='} '{wfmConfigId}'
			{';'}'''
		logger.info( f"querying db for execute_get_schedule_task_category... = {_query}" )	
		cursor.execute(_query)		
		result_get = cursor.fetchall()
		result_get = list(result_get)
		if len(result_get) > 0:
			df = pd.DataFrame(result_get, columns=['customerId', 'wfmConfigId', 'scheduleRequestId', 'taskCategoryId','workgroupId'])
			attributes = df.to_json(orient='records')
			attributes = json.loads(attributes)			
		return attributes
	
	def execute_delete_schedule_adherance_staging(con,cursor,event):
		
		try: 
			customer_id = event['customerId']
			wfmConfigId = event['wfmConfigId']
			schedule_request_id= int(event['scheduleRequestId'])
			schedule_adherance_table = WFMConstant.SCHEDULE_REQUEST_ADHERANCE_TABLE
			_delete_query = f'''{'DELETE FROM '} {schedule_adherance_table} {'where customer_id='}{customer_id} {'and wfm_config_id='}'{wfmConfigId}' {'and schedule_request_id = '} {int(schedule_request_id)} '''
			logger.info( f"querying db for execute_delete_schedule_adherance_staging... = {_delete_query}" )	
			cursor.execute(_delete_query)
			con.commit()
			res_update = cursor.rowcount
		except Exception as e:
			traceback.print_exc()
			error = traceback.format_exc()
			print("Errors", error)
			return

	def execute_insert_adherance_staging(con,cursor,event,task_category_ids):
		try:
			if 'email' in event:
				created_by = event.get('email')
			else:
				created_by = 'SYSTEM'
			updated_by = created_by
				
			customer_id = event['customerId']
			wfmConfigId = event['wfmConfigId']
			schedule_request_id= int(event['scheduleRequestId'])
			schedule_adherance_table = WFMConstant.SCHEDULE_REQUEST_ADHERANCE_TABLE
			created_timestamp = event['created_timestamp']
			updated_timestamp= created_timestamp
			
			for task_category_id in task_category_ids:
				
				schedule_request_Adherance_data=(customer_id,wfmConfigId,schedule_request_id,task_category_id,created_timestamp,created_by,updated_timestamp,updated_by)
				_query = f'''{'INSERT INTO '} {schedule_adherance_table}
							{' (customer_id, wfm_config_id, schedule_request_id,task_category_id,created_timestamp,created_by,updated_timestamp,updated_by) VALUES '} 
							{schedule_request_Adherance_data}''' 
				logger.info( f"querying db for execute_insert_adherance_staging... = {_query}" )				
				_query_output = cursor.execute(_query)
				con.commit()
		except Exception as e:
			traceback.print_exc()
			error = traceback.format_exc()
			print("Errors", error)  

	@staticmethod    
	def get_all_workgroup(cursor,schedule_request_workgroup_table,workgroup_agents_table,customer_id,wfmConfigId,schedule_request_id):
		try:
			''' get all workgroupid '''
			get_workgroup_ids_query= f'''
						{'SELECT count(*),schwg.workgroup_id'}
						{'FROM '} {schedule_request_workgroup_table} {'schwg'}
						{'LEFT JOIN '} {workgroup_agents_table} {'wga'}
						 		{'ON wga.workgroup_id=schwg.workgroup_id'}
						{'WHERE schwg.customer_id='} {customer_id}
								{'AND schwg.wfm_config_id='} '{wfmConfigId}'
								{'AND schwg.schedule_request_id='} {schedule_request_id} 
						{'GROUP BY schwg.workgroup_id '}'''
			logger.info( f"querying db for get_all_workgroup... = {get_workgroup_ids_query}" )				
			cursor.execute(get_workgroup_ids_query)			
			columns = list(cursor.description)
			result_get = cursor.fetchall()
			result_get = list(result_get)
			if len(result_get) > 0:
				df=pd.DataFrame(result_get,columns=['workgroupAgentCount','workgroupId'])
				df_workgroup=df
				df_workgroup=df_workgroup.drop(['workgroupAgentCount'], axis=1)
				workgroupIds=df_workgroup.values.tolist()

				for i in range(0,len(workgroupIds)):
					workgroupIds[i]=workgroupIds[i][0]
				workgroupIds=tuple(workgroupIds)

				workgroupDetails = df.to_json(orient='records')
				workgroupDetails = json.loads(workgroupDetails)
			
			return workgroupIds,workgroupDetails
		except Exception as e:
			traceback.print_exc()
			error = traceback.format_exc()
			print("Errors", error)

	def execute_agents_snap_shot(con,cursor,event,allagents,postgres_secret_id):
		try:
			''' Delete records from snapshot '''
			logger.info( f"inserting the agents snapshot into the db...{allagents}" )
			schedule_request_id = int(event['scheduleRequestId'])
			delete_query = f'''{'DELETE FROM '} {WFMConstant.AGENTS_SNAPSHOT_TABLE}
							{'WHERE customer_id = '} {event['customerId']}
							{'AND wfm_config_id = '} '{event['wfmConfigId']}'
							{'AND schedule_request_id = '} {schedule_request_id}'''
			cursor.execute(delete_query)
			
			''' Convert records into dataframe '''
			agents_snap_shot_df = pd.DataFrame(allagents, columns=['customerId','wfmConfigId', 'workgroupId','workgroupName','workplan_id', 'workplanId','workplanName','agentId','state','agentName','emailId', 'divisionName', 'divisionId','ruleId','ruleName','createdTimestamp','createdBy','updatedTimestamp','updatedBy'])
			agents_snap_shot_df['schedule_request_id'] = schedule_request_id
			
			''' Drop columns that are not needed then rename '''
			agents_snap_shot_df.drop(['workplanId','ruleId','ruleName'], axis=1, inplace=True)
			agents_snap_shot_df.rename(columns={'customerId':'customer_id','wfmConfigId':'wfm_config_id', 'workgroupId':'workgroup_id','workgroupName':'workgroup_name','workplanName':'workplan_name','agentId':'agent_id','agentName':'agent_name','emailId':'emailid', 'divisionName':'division_name', 'divisionId':'division_id','createdTimestamp':'created_timestamp','createdBy':'created_by','updatedTimestamp':'updated_timestamp','updatedBy':'updated_by'}, inplace = True)

			''' insert records into database '''
			agents_snap_shot_table = WFMConstant.AGENTS_SNAPSHOT_TABLE.split('.')[-1]
			wr.postgresql.to_sql(df=agents_snap_shot_df,table=agents_snap_shot_table,schema=WFMConstant.SCHEMA_NAME,mode='append',con=con,use_column_names=True)

		except Exception as e:
			traceback.print_exc()
			error = traceback.format_exc()
			print("Error creating snapshot for agents table", error)