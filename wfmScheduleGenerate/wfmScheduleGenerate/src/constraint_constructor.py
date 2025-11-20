import math
import numpy as np
import pulp


class WorkTime(object):
    """
    Static class that represents time units and 
    methods to convert time units between each other.
    """
    HOUR = 'hour'
    INTERVAL = 'interval'
    SHIFT = 'shift'
    DAY = 'day'
    WEEK = 'week'
    COUNT = 'count'

    NUM_SHIFTS_IN_DAY = 1
    """Number of shifts in a day."""

    NUM_HOURS_IN_SHIFT = 8
    """Number of hours in a shift."""

    NUM_DAYS_IN_WEEK = 7
    """Number of days in a week."""

    # TODO: If interval = 15 min, need to add logic to support different interval length
    # NUM_INTERVALS_IN_HOUR = 4
    # """Number of intervals in an hour."""

    PROBLEM1_TIME_UNITS = [HOUR, DAY, SHIFT, WEEK]
    """The time units to use for Problem1."""

    PROBLEM2_TIME_UNITS = [DAY, HOUR]
    """The time units to use for Problem2."""

    @staticmethod
    def _is_hour(time_unit_name: str) -> bool:
        return time_unit_name == WorkTime.HOUR

    @staticmethod
    def _is_interval(time_unit_name: str) -> bool:
        return time_unit_name == WorkTime.INTERVAL

    @staticmethod
    def _is_shift(time_unit_name: str) -> bool:
        return time_unit_name == WorkTime.SHIFT

    @staticmethod
    def _is_day(time_unit_name: str) -> bool:
        return time_unit_name == WorkTime.DAY

    @staticmethod
    def _is_week(time_unit_name: str) -> bool:
        return time_unit_name == WorkTime.WEEK

    @staticmethod
    def _hours_to_shift(hours_num: int, num_hours_in_shift: int, round_method: str) -> int:
        if round_method == 'ceil':
            return math.ceil(hours_num / num_hours_in_shift)
        elif round_method == 'floor':
            return math.floor(hours_num / num_hours_in_shift)

    @staticmethod
    def _days_to_shift(days_num: int, num_shifts_in_day: int) -> int:
        return days_num * num_shifts_in_day

    @staticmethod
    def _weeks_to_shift(weeks_num: int, num_shifts_in_day: int, num_days_in_week) -> int:
        return weeks_num * num_shifts_in_day * num_days_in_week

    @staticmethod
    def _hours_to_interval(hours_num: int, interval_length: int) -> int:
        """
        Calculate number of intervals given hours and interval length:
        (hours * 60 minutes) / interval_length
        """
        num_intervals = int(hours_num * 60 / interval_length)
        return num_intervals

    @staticmethod
    def _days_to_interval(days_num: int, interval_length: int):
        """
        Calculate number of intervals given days and interval length:
        (number_of_days * 24 hours * 60 minutes) / interval_length
        """
        num_intervals = int((days_num * 24 * 60) / interval_length)
        return num_intervals

    @staticmethod
    def _is_problem1(time_unit_name: str) -> bool:
        return time_unit_name in WorkTime.PROBLEM1_TIME_UNITS

    @staticmethod
    def _is_problem2(time_unit_name: str) -> bool:
        return time_unit_name in WorkTime.PROBLEM2_TIME_UNITS

    @staticmethod
    def time_to_interval(time_unit_name: str, time_value: int, interval_length) -> int:
        """
        Converts input time unit to "interval" unit.

        Args:
            time_unit_name (str): The name of time unit ['hour', 'day'].
            time_value (int): The input time value to convert.

        Returns:
            int: Number of intervals.

        """

        if isinstance(time_value, str):
            time_value = int(time_value)
        if WorkTime._is_hour(time_unit_name):
            return WorkTime._hours_to_interval(time_value, interval_length)
        elif WorkTime._is_day(time_unit_name):
            return WorkTime._days_to_interval(time_value, interval_length)

    @staticmethod
    def time_to_shift(time_unit_name: str, time_value: int, shift_details, round_method='ceil') -> int:
        """
        Converts input time unit to "shift" time unit.
        The method is applicable for "agent per shift" problem.

        Args:
            time_unit_name (list[str]): The name of time unit ['hour', 'day', 'shift', 'week'].
            time_value (int): The input time value to convert.

        Returns:
            int: Number of shifts.
        """

        # assert WorkTime._is_problem1(time_unit_name), f'Rule unit {time_unit_name} cannot be converted to "shift"'
        if isinstance(time_value, str):
            time_value = int(time_value)
        shift_duration_hours = shift_details['shift_duration_hours']
        num_shifts_in_day = shift_details['num_shifts_in_day']
        # num_days_in_week = shift_details['num_days_in_week']
        if WorkTime._is_hour(time_unit_name):
            return WorkTime._hours_to_shift(time_value, shift_duration_hours, round_method)
        elif WorkTime._is_day(time_unit_name):
            return WorkTime._days_to_shift(time_value, num_shifts_in_day)
        elif WorkTime._is_shift(time_unit_name):
            return time_value
        # elif WorkTime._is_week(time_unit_name):
        #     return WorkTime._weeks_to_shift(time_value)

    @staticmethod
    def shifts_to_weeks(num_shifts: int) -> int:
        """
        Converts "shift" time unit to "week" time unit.

        Args:
            num_shifts (int): Number of shifts.

        Returns:
            int: Number of weeks.
        """
        return math.ceil(num_shifts / WorkTime.NUM_DAYS_IN_WEEK)


class ConstraintConstructor():
    """
    Class that adds constraints to pulp problems.
    It either parses the rules or adds constraints from workplan data.\n
    The class maintain two pulp problems:\n
    * Problem1: agent-shift optimization.
    * Problem2: agent-task optimization.
    """

    RULE_TARGETS_PROBLEM1 = [WorkTime.HOUR,
                             WorkTime.DAY, WorkTime.WEEK]
    """Rule targets to use for Problem1."""

    RULE_TARGETS_PROBLEM2 = [WorkTime.HOUR,
                             WorkTime.DAY, WorkTime.SHIFT]
    """Rule targets to use for Problem2."""

    RULE_UNITS_PROBLEM1 = [*WorkTime.PROBLEM1_TIME_UNITS, 'count']
    """Rule units to use for Problem1."""

    RULE_UNITS_PROBLEM2 = [*WorkTime.PROBLEM2_TIME_UNITS, 'count']
    """Rule units to use for Problem2."""

    RULE_APPLIED_TO = ['sum', 'seq']
    """Indicates which constraint type (sum or sequence) apply to a problem."""

    RULE_AGGREGATIONS = ['time', 'agent']
    """Indicates on what dimension to aggregate in a constraint."""

    RULE_VARIABLES = ['work', 'rest']
    """Indicates which binary variable is applicable in the constraint."""

    BOUNDARY_MAP = {'min': pulp.LpConstraintGE,
                    'max': pulp.LpConstraintLE, 'equal': pulp.LpConstraintEQ}
    """Indicates boundary pulp values that are acceptable in pulp constraints"""

    def __init__(self, problem: pulp.LpProblem, rule_name: str,
                 rule_data: dict, var_details: dict, problem_type: str):
        self.rule_name = rule_name
        self.rule_id = rule_data.get('rule_id')
        self.rule_target = rule_data.get('rule_target')
        self.rule_applied_to = rule_data.get('rule_applied_to')
        self.rule_aggregation = rule_data.get('rule_aggregation')
        self.rule_variable = rule_data.get('rule_variable')
        self.min = rule_data.get('min')
        self.max = rule_data.get('max')
        self.rule_details = {'min': self.min, 'max': self.max}
        self.var_details = var_details
        self.problem = problem
        self.problem_type = problem_type
        self.interval_length = None
        self.shift_duration = None
        self.shift_duration_hours = None

        self.agents_num = None

    def _get_variable_details_prob1(self) -> str:
        """
        Get variable details for Problem1.

        Returns:
            agents (range[int]): Range of agents.
            shifts_per_day_map (list): List with number of shifts per day.
            variable (pulp.LpVariable): The pulp variable with all variables
                for Problem1.
        """
        agents = self.var_details['agents']
        shifts_per_day_map = self.var_details['shifts_per_day_map']
        variable = self.var_details['variable']
        min_variable = self.var_details['min_variable']
        y_variable = self.var_details['y_variable']

        agents = list(agents.values())
        self.agents = agents
        self.agents_num = len(agents)

        return agents, shifts_per_day_map, variable, min_variable, y_variable

    def _get_variable_details_prob2(self):
        """
        Get variable details for Problem2.

        Returns:
            variables (dict): The dictionary with all pulp variables for Problem2.
            num_t_intervals (range[int]): Range of intervals.
            agents_per_shift (range[int]): Range of agents.
            tasks_intervals (list): The list of tasks with corresponding
                indexes of interval's start and end time.

        """

        num_t_intervals = self.var_details['num_t_intervals']
        agents_per_shift = self.var_details['agents_per_shift']
        tasks_intervals = self.var_details['tasks_intervals']
        variables = self.var_details['variables']
        agents_per_interval = self.var_details['agents_per_interval']
        algo_configs = self.var_details['algo_configs']

        self.interval_length = algo_configs['interval_length']
        self.shift_duration = algo_configs['shift_duration']
        self.shift_duration_hours = self._get_hours_from_time(algo_configs['shift_duration'])

        if self.rule_name == 'workplan':
            tasks_intervals.setdefault('onqueue', [[0, num_t_intervals - 1]])

        self.agents = agents_per_shift
        self.agents_num = len(agents_per_shift)
        return variables, num_t_intervals, agents_per_shift, \
            tasks_intervals, agents_per_interval

    def _get_num_shifts_per_day(self):
        _, _, variable, min_variable, y_variable = self._get_variable_details_prob1()
        variable_list = list(variable.keys())
        variable_dict = {}
        for var in variable_list:
            variable_dict.setdefault(var[:3], [])
            variable_dict[var[:3]].append(var)
        number_of_shifts = set([len(x) for x in list(variable_dict.values())])
        if len(number_of_shifts) == 1:
            self.num_of_shifts_per_day = list(number_of_shifts)[0]
        else:
            raise Exception(
                f'Different number of shifts per day')

    def _get_hours_from_time(self, timestr: str) -> int:
        return int(timestr.split(':')[0])

    def _sum_durations(self, durations: list):
        return sum([self._get_hours_from_time(x) for x in durations])

    def _add_constraint_to_problem(self, constraint, elastic: bool = False, penalty: int = 1000):
        if isinstance(elastic, bool):
            # Any rule will be allowed to be elastic (if elastic=True)
            pass
        elif isinstance(elastic, list):
            # Apply elastic constraint only if the rule is allowed to be elastic
            elastic = self.rule_id in elastic
        else:
            raise TypeError("Expected elastic to be bool or list")

        if elastic:
            elastic_subproblem = pulp.FixedElasticSubProblem(
                constraint, penalty=penalty)
            self.problem.extend(elastic_subproblem)
        else:
            self.problem += constraint

    def _get_condition_value_from_rules(self, boundary_name, agent=None, schedule_details=None):
        rule_details = self.rule_details[boundary_name]
        if agent:
            agent_token = agent['token']
            workgroup_id = [x['worgroup_id']
                            for x in self.agents if x['token'] == agent_token][0]
            rule_to_apply = [
                x for x in rule_details if x['workgroupid'] == workgroup_id]
            if len(rule_to_apply) == 0:
                return None
            rule_to_apply = rule_to_apply[0]

            condition_value = int(rule_to_apply['value'])
        else:
            condition_value = max([int(x['value']) for x in rule_details])

            rule_to_apply = rule_details[0]
        rule_unit_name = rule_to_apply['unit']
        if rule_unit_name in WorkTime.PROBLEM1_TIME_UNITS and \
                self.problem_type == 'Problem1' and schedule_details:
            if self.rule_target == 'day' and boundary_name == 'min' and rule_unit_name == 'hour':
                condition_value = WorkTime.time_to_shift(
                    rule_unit_name, condition_value, schedule_details, 'floor')
            else:
                condition_value = WorkTime.time_to_shift(
                    rule_unit_name, condition_value, schedule_details)

        if rule_unit_name in WorkTime.PROBLEM2_TIME_UNITS and self.problem_type == 'Problem2':
            condition_value = WorkTime.time_to_interval(
                rule_unit_name, condition_value, self.interval_length)

        return condition_value

    def _define_constraint(self, variables, boundary_name, condition_value, condition_name_prefix=''):
        boundary = ConstraintConstructor.BOUNDARY_MAP[boundary_name]
        condition_name_base = self.rule_name + '_' + \
                              self.rule_variable + '_' + boundary_name
        constraint = pulp.LpConstraint(variables, boundary,
                                       condition_name_base + condition_name_prefix,
                                       condition_value)
        return constraint

    def _get_sum_rule_prob1(self, boundary_name: str, elastic: bool or list = False) -> None:
        """
        Adds constraint for sum rule to Problem1.

        Args:
            boundary_name (str): "min" or "max".
            elastic (bool or list): whether constraint should be elastic, default False
        """

        agents, shifts_per_day_map, variable, min_variable, y_variable = self._get_variable_details_prob1()

        if self.rule_aggregation == 'time':
            if self.rule_target == 'week':
                for agent_num, agent in enumerate(agents):
                    for week_num, week_details in shifts_per_day_map.items():
                        var_names = []
                        vars_to_add = []
                        # here we do not need to calculate number of shifts in a day
                        num_shifts_in_day = 1
                        shifts_durations = [self._get_hours_from_time(shift_details)
                                            for day_details in week_details.values()
                                            for shift_details in day_details.values()]
                        shift_details = {'num_shifts_in_day': num_shifts_in_day,
                                         'shift_duration_hours': sum(shifts_durations) // len(shifts_durations)}

                        condition_value = self._get_condition_value_from_rules(
                            boundary_name, agent, shift_details)
                        if condition_value:
                            for day_num, day_details in week_details.items():
                                for shift_num, shift_details in day_details.items():
                                    var_name = f'(w{str(week_num)}_' + \
                                               f'd{str(day_num)}_' + \
                                               f's{str(shift_num)})'
                                    var_names.append(var_name)
                                    vars_to_add.append(
                                        variable[(agent_num, week_num, day_num, shift_num)])
                            constraint = self._define_constraint(sum(vars_to_add),
                                                                 boundary_name,
                                                                 condition_value,
                                                                 f'_a{str(agent_num)}_' +
                                                                 '_'.join(var_names)
                                                                 )
                            self._add_constraint_to_problem(
                                constraint, elastic)
            elif self.rule_target == 'day':
                for agent_num, agent in enumerate(agents):
                    for week_num, week_details in shifts_per_day_map.items():
                        for day_num, day_details in week_details.items():
                            num_shifts_in_day = len(day_details.keys())
                            shifts_durations = list(day_details.values())
                            shifts_durations = self._sum_durations(shifts_durations)

                            shift_details = {'num_shifts_in_day': num_shifts_in_day,
                                             'shift_duration_hours': shifts_durations}

                            condition_value = self._get_condition_value_from_rules(
                                boundary_name, agent, shift_details)
                            if condition_value:
                                coonstraint_prefix = f'_a{str(agent_num)}' + f'_w{str(week_num)}' + \
                                                     f'_d{str(day_num)}'
                                variables_to_add = [variable[(agent_num, week_num, day_num, shift_num)]
                                                    for shift_num in day_details.keys()]
                                constraint = self._define_constraint(sum(variables_to_add),
                                                                     boundary_name,
                                                                     condition_value,
                                                                     coonstraint_prefix)

                                self._add_constraint_to_problem(
                                    constraint, elastic)
            else:
                for agent_num, agent in enumerate(agents):
                    condition_value = self._get_condition_value_from_rules(
                        boundary_name, agent)
                    if condition_value:
                        for week_num, week_details in shifts_per_day_map.items():
                            for day_num, day_details in week_details.items():
                                coonstraint_prefix = f'_a{str(agent_num)}' + f'_w{str(week_num)}' + \
                                                     f'_d{str(day_num)}'
                                vars_to_add = [variable[(agent_num, week_num, day_num, shift_num)] for
                                               shift_num in day_details.keys()]
                                constraint = self._define_constraint(sum(vars_to_add),
                                                                     boundary_name,
                                                                     condition_value,
                                                                     coonstraint_prefix)
                                self._add_constraint_to_problem(
                                    constraint, elastic)
        elif self.rule_aggregation == 'agent':
            # TODO:
            # Example
            # https://coin-or.github.io/pulp/guides/how_to_elastic_constraints.html
            condition_value = self._get_condition_value_from_rules(
                boundary_name)
            if condition_value:
                for week_num, week_details in shifts_per_day_map.items():
                    for day_num, day_details in week_details.items():
                        for shift_num, shift_details in day_details.items():
                            coonstraint_prefix = f'_w{str(week_num)}' + \
                                                 f'_d{str(day_num)}' + f'_s{str(shift_num)}'
                            vars_to_add = [variable[(agent_num, week_num, day_num, shift_num)] for
                                           agent_num in range(self.agents_num)]
                            constraint = self._define_constraint(sum(vars_to_add),
                                                                 boundary_name,
                                                                 condition_value,
                                                                 coonstraint_prefix)
                            self._add_constraint_to_problem(
                                constraint, elastic)

    def _get_sum_rule_prob2(self, boundary_name: str, elastic: bool or list = False) -> None:
        """
        Adds constraint for sum rule to Problem2.

        Args:
            boundary_name (str): "min" or "max".
        """
        variables, num_t_intervals, agents_per_shift, tasks_intervals, _ = self._get_variable_details_prob2()
        queue_variable = variables['onqueue']
        if self.rule_aggregation == 'time':
            for n, agent in enumerate(agents_per_shift):
                condition_value = self._get_condition_value_from_rules(
                    boundary_name, agent)
                if condition_value:
                    variables_to_sum = sum(
                        queue_variable[(p, n)] for p in range(num_t_intervals))
                    constraint = self._define_constraint(variables_to_sum,
                                                         boundary_name,
                                                         condition_value,
                                                         '_a' + str(n))
                    self._add_constraint_to_problem(constraint, elastic)

        elif self.rule_aggregation == 'agent':
            # NOTE, FIXME: Maybe this is not the best way to go?
            # This sets the 'staff_required' value to 0, because every agent must be present at the meeting.
            meeting_intervals = []
            if 'meeting' in tasks_intervals.keys() and self.rule_name == 'staff_required':
                for interval in tasks_intervals['meeting']:
                    meeting_intervals.extend(
                        list(range(interval['start_task_interval'], interval['end_task_interval'] + 1)))
            for p in range(num_t_intervals):
                if self.rule_variable == 'work':
                    condition_value = self._get_condition_value_from_rules(
                        boundary_name)
                    if condition_value:
                        if p in meeting_intervals:
                            condition_value = 0
                        variables_to_sum = sum(
                            queue_variable[(p, n)] for n in range(self.agents_num))
                        constraint = self._define_constraint(variables_to_sum,
                                                             boundary_name,
                                                             condition_value,
                                                             '_i' + str(p))
                        # agents_per_interval[p]) #TODO
                        self._add_constraint_to_problem(constraint, elastic)

    def _create_sequence_for_seq_min_rule(self, start_sequence_idx: int,
                                          variable: pulp.LpVariable, variable_list: list,
                                          mask: list, mask_length: int, start_idx_interval: int = 0) -> None:
        """
        Creates lists of sequences with pulp Variables
        that will be used to create min sequence constraints.

        This function creates sequences of pulp Varialbes for
        specific agent starting with a given variable in variable_list.
        The index of first variable in sequence is defined by start_sequence_idx.
        The length of sequence is defined by mask_length. The sequence of variables
        will be multiplied by mask.

        Args:
            start_sequence_idx (int): The index of first variable in sequence.
            variable (pulp.Variable): Problem variable.
            variable_list (list[pulp.Variable]): Agent's variable list.
            mask (list[int]): Used to multiply with sequence.
            mask_length (int): The mask length.

        Returns:
            var_names_to_add (list[list[str]]): The lists of sequence names in sequences.
            consecutive_days (list[list[pulp.Variable]]): The lists of pulp variables in sequences.

        """
        var_names_to_add = []
        consecutive_days = []
        if start_sequence_idx + mask_length <= len(variable_list):

            var_names = variable_list[start_sequence_idx:
                                      start_sequence_idx + mask_length]
            if self.problem_type == 'Problem1':
                number_of_intervals = len(set([x[0] for x in var_names]))
            else:
                number_of_intervals = len(set([x[1] for x in var_names]))
            is_first_day = var_names[0] == variable_list[0]
            is_last_days = var_names[-1] == variable_list[-1]

            if is_first_day:
                mask_first_days = mask[1:]
                var_names_first_days = var_names[:-1]
                vars_to_add_first_days = [mask_first_days[n] * variable[x]
                                          for n, x in enumerate(var_names_first_days)]
                var_names_first_days = ['..'] + var_names_first_days
                var_names_to_add.append(var_names_first_days)
                consecutive_days.append(vars_to_add_first_days)

            if number_of_intervals == 1:
                vars_to_add = [mask[n] * variable[x]
                               for n, x in enumerate(var_names)]
                var_names_to_add.append(var_names)
                consecutive_days.append(vars_to_add)

            if is_last_days:
                mask_last_days = mask[:-1]
                var_names_last_days = var_names[1:]
                vars_to_add_last_days = [mask_last_days[n] * variable[x]
                                         for n, x in enumerate(var_names_last_days)]
                var_names_last_days = var_names_last_days + ['..']
                var_names_to_add.append(var_names_last_days)
                consecutive_days.append(vars_to_add_last_days)

        return var_names_to_add, consecutive_days

    def _create_sequence_for_seq_max_rule(self, start_sequence_idx: int,
                                          variable: pulp.LpVariable,
                                          variable_list: list, mask_length: int):
        """
        Creates lists of sequences with pulp Variables
        that will be used to create max sequence constraints.

        This function creates sequences of pulp Varialbes for
        specific agent starting with a given variable in variable_list.
        The index of first variable in sequence is defined by start_sequence_idx.
        The length of sequence is defined by mask_length.

        Args:
            start_sequence_idx (int): The index of first variable in sequence.
            variable (pulp.Variable): Problem variable.
            variable_list (list[pulp.Variable]): Agent's variable list.
            mask_length (int): The mask length.

        Returns:
            var_names_to_add (list[str]): The list of sequence names in sequence.
            consecutive_days (list[pulp.Variable]): The list of pulp variables in sequence.
        """

        var_names = []
        vars_to_add = []
        if start_sequence_idx + mask_length <= len(variable_list):
            var_names = [variable_list[start_sequence_idx: start_sequence_idx + mask_length]
                         for n, x in enumerate(variable_list[start_sequence_idx: start_sequence_idx + mask_length])][0]

            vars_to_add = [variable[x]
                           for x in variable_list[start_sequence_idx: start_sequence_idx + mask_length]]

        return [var_names], [vars_to_add]

    def _adjust_condition_value_according_to_shifts_num(self, condition_value, variables, idx):

        variables_for_seq_constraint = [
            x for x in variables if x[-2] >= idx and x[-2] < idx + condition_value]
        adjusted_condition_value = len(variables_for_seq_constraint)
        return adjusted_condition_value if adjusted_condition_value > condition_value else condition_value

    def _get_seq_rule_prob(self, boundary_name: str, elastic: bool = False, variable=None,
                           interval_from_workplan=None) -> None:
        """
        Adds "min" and "max" constraints for sequence rule to Problem1.

        Args:
            boundary_name (str): "min" or "max".
        """
        var_to_use_in_seq = variable
        if self.problem_type == 'Problem1':
            _, _, _, min_variable, _ = self._get_variable_details_prob1()
            var_to_use_in_seq = min_variable
        variable_list = list(var_to_use_in_seq.keys())

        if self.problem_type == 'Problem2':
            variable_list = list(variable.keys())
            variable_list = sorted(
                variable_list, key=lambda x: x[1], reverse=False)
        variable_dict = {}
        if self.problem_type == 'Problem1':
            agent_idx = 0
        else:
            agent_idx = 1
        for var in variable_list:
            variable_dict.setdefault(var[agent_idx], [])
            variable_dict[var[agent_idx]].append(var)
        for agent_num, agent_variable_list in variable_dict.items():
            agent = self.agents[agent_num]
            if self.rule_name == 'workplan':
                condition_value = self._get_condition_value_from_workplan(
                    interval_from_workplan, agent)
            else:
                condition_value = self._get_condition_value_from_rules(
                    boundary_name, agent)
            if condition_value:

                for i, _ in enumerate(agent_variable_list):
                    if self.problem_type == 'Problem1':
                        adjusted_condition_value = self._adjust_condition_value_according_to_shifts_num(condition_value,
                                                                                                        agent_variable_list,
                                                                                                        i)
                    else:
                        adjusted_condition_value = condition_value

                    for mask_length in range(1, adjusted_condition_value + 1):
                        var_names = vars_to_add = None
                        full_seq_length = mask_length + 2
                        mask = np.ones((full_seq_length), dtype=int)
                        if self.rule_variable == 'work' or self.rule_name == 'workplan':
                            mask[1:-1] = mask[1:-1] * -1
                        elif self.rule_variable == 'rest':
                            mask = mask * -1
                        if i + full_seq_length <= len(agent_variable_list):
                            if boundary_name == 'min' and mask_length < adjusted_condition_value:
                                var_names, vars_to_add = self._create_sequence_for_seq_min_rule(
                                    i % len(agent_variable_list),
                                    var_to_use_in_seq,
                                    agent_variable_list,
                                    mask,
                                    full_seq_length)
                        if i + full_seq_length <= len(agent_variable_list) + 1:
                            if boundary_name == 'max' and mask_length == adjusted_condition_value:
                                var_names, vars_to_add = self._create_sequence_for_seq_max_rule(i %
                                                                                                len(
                                                                                                    agent_variable_list),
                                                                                                var_to_use_in_seq,
                                                                                                agent_variable_list,
                                                                                                mask_length + 1)

                        if vars_to_add:
                            for j, sub_vars in enumerate(vars_to_add):
                                var_names_str = [
                                    '(' + '_'.join([str(y) for y in x]) + ')' for x in var_names[j]]

                                target_condition_value = mask_length if boundary_name == 'max' else - mask_length + 1
                                if self.rule_variable == 'rest':
                                    target_condition_value = -1
                                # TODO: Add elastic variant here
                                constraint = self._define_constraint(sum(sub_vars),
                                                                     boundary_name,
                                                                     target_condition_value,
                                                                     '_'.join(
                                                                         var_names_str)
                                                                     )
                                if self.rule_variable == 'meeting':
                                    # NOTE: Disable elastic constraints for meeting task for now, maybe change this later...
                                    self._add_constraint_to_problem(
                                        constraint, elastic=False)
                                else:
                                    self._add_constraint_to_problem(
                                        constraint, elastic=elastic)

    def _create_constraint_for_problem1(self, boundary_name: str,
                                        elastic: bool = False) -> None:
        """
        Adds "sum" or "sequence" constraint to Problem1.

        If it is "min" constraint with rule_target "day" and
        rule unit "hour" then numerical value of constraint target should be
        rounded down. The raw input numerical value of constraint target
        will be recalculated to "shift" value.

        Args:
            boundary_name (str): "min" or "max".
            boundary (int): 1 for Greater or Equal or -1 for Less or Equal.
        """

        if self.rule_applied_to == 'sum':
            # TODO: Add elastic here
            self._get_sum_rule_prob1(boundary_name, elastic=elastic)
        elif self.rule_applied_to == 'seq':
            # TODO: Add elastic here
            self._get_seq_rule_prob(boundary_name, elastic=elastic)

    def _create_constraint_for_problem2(self, boundary_name: str,
                                        elastic: bool or list = False) -> None:
        """
        Adds "sum" constraint to Problem2.

        The raw input numerical value of constraint target
        will be recalculated "interval" value.

        Args:
            boundary_name (str): "min" or "max".
        """

        if self.rule_applied_to == 'sum':
            self._get_sum_rule_prob2(boundary_name, elastic=elastic)

    def _get_condition_value_from_workplan(self, interval, agent, whole_shift=False):

        agent_workplan_id = agent['workplan_id']
        if whole_shift:
            agent_intervals = [
                x for x in interval if x['workplan_id'] == agent_workplan_id]
            if agent_intervals:
                return sum([int(sub_interval['task_duration']) for sub_interval in agent_intervals])

        else:
            workplan_id = interval['workplan_id']
            if workplan_id == agent_workplan_id:
                return int(interval['task_duration'])

    def add_constraints_from_workplan(self, elastic: bool = False) -> None:
        """
        Add constraints form workpan for each tasks.

        The function restricts the number of occurance for each task.
        """
        variables, num_t_intervals, agents_per_shift, \
            tasks_intervals_im, _ = self._get_variable_details_prob2()
        for task_name, task_intervals in tasks_intervals_im.items():
            # constraints that limit the number of tasks for a given time slots
            boundary_name = 'equal'
            self.rule_variable = task_name
            boundary_name = 'equal'
            if task_intervals:
                for interval in task_intervals:
                    start_task_interval = interval['start_task_interval']
                    end_task_interval = interval['end_task_interval']

                    if start_task_interval != 0 and end_task_interval < num_t_intervals and len(interval) > 0:
                        for n, agent in enumerate(agents_per_shift):
                            condition_value = self._get_condition_value_from_workplan(
                                interval, agent)
                            if condition_value:
                                variables_to_sum = sum(variables[task_name][(p, n)]
                                                       for p in range(start_task_interval, end_task_interval + 1))
                                time_slot_name = f'{start_task_interval}-{end_task_interval}'

                                constraint = self._define_constraint(variables_to_sum,
                                                                     boundary_name,
                                                                     condition_value,
                                                                     f'_a{str(n)}' + f'_time_slot({time_slot_name})')
                                if task_name == "meeting":
                                    # NOTE: Disable elastic constraints for meeting task for now, maybe change this later...
                                    self._add_constraint_to_problem(
                                        constraint, elastic=False, penalty=1000)
                                else:
                                    self._add_constraint_to_problem(
                                        constraint, elastic=elastic, penalty=1000)

                # TODO: Skip elastic constraints here
                # constraints that limit the number of tasks in a whole shift
                for n, agent in enumerate(agents_per_shift):
                    condition_value = self._get_condition_value_from_workplan(
                        task_intervals, agent, whole_shift=True)
                    if condition_value:
                        boundary_name = 'equal'
                        variables_to_sum = sum(
                            variables[task_name][(p, n)] for p in range(num_t_intervals))
                        constraint = self._define_constraint(variables_to_sum,
                                                             boundary_name,
                                                             condition_value,
                                                             f'_a{n}' + '_shift')
                        self.problem += constraint

                # add min seq constraints for each task
                if task_name not in ['onqueue']:
                    boundary_name = 'min'
                    variable = variables[task_name]
                    last_end_seq_interval = None
                    for interval in task_intervals:
                        start_task_interval = interval['start_task_interval']
                        end_task_interval = interval['end_task_interval']
                        start_seq_interval = max(start_task_interval, 0)
                        if last_end_seq_interval and start_seq_interval < last_end_seq_interval:
                            start_seq_interval = last_end_seq_interval
                        end_seq_interval = min(
                            end_task_interval, num_t_intervals)
                        last_end_seq_interval = end_seq_interval
                        variable_adjusted = {k: v for k, v in variable.items()
                                             if k[0] <= end_seq_interval and k[0] >= start_seq_interval}
                        self._get_seq_rule_prob(boundary_name,
                                                elastic=elastic,
                                                variable=variable_adjusted,
                                                interval_from_workplan=interval)

    def create_constraint(self, elastic: bool = False) -> None:
        """
        Adds constraints to Problem1 or Problem2.

        The function iterates over rule's boundaries (min or max)
        and adds constraints to Problem1 or Problem2 based on
        given rule_unit_name and rule_target.
        """
        for boundary_name, boundary_value in self.rule_details.items():
            if boundary_value:
                if self.problem_type == 'Problem1' and self.rule_target in ConstraintConstructor.RULE_TARGETS_PROBLEM1:
                    self._create_constraint_for_problem1(
                        boundary_name, elastic=elastic)
                elif self.problem_type == 'Problem2' and self.rule_target in ConstraintConstructor.RULE_TARGETS_PROBLEM2:
                    self._create_constraint_for_problem2(
                        boundary_name, elastic=elastic)
