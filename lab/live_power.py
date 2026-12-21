"""Reviewed current-state power components, shared by live forecasts and inversion.

Natural language is retained as evidence in the offline configuration, never parsed
here. Response variants are scenarios, not an assumed opponent action or probability.
"""
from fractions import Fraction
from functools import lru_cache
import json
import math
from pathlib import Path

from . import battle_data
from .ruleset import canonical_hash

CONFIG = Path(__file__).resolve().parents[1] / "data/rules/reviewed-live-power-1.json"


@lru_cache(maxsize=64)
def _choice_specification(sid, stamp):
    from .choice_runtime import rules as choice_rules
    from .live_damage import _rules
    data = choice_rules()
    row = data['skills'].get(str(sid))
    if row is None or not any(op['op'] in ('damage', 'damage.sequence')
                              for option in row['options'] for op in option):
        return None
    catalog, rules = _rules()
    if data['snapshot_id'] != catalog['snapshot_id'] or canonical_hash(rules.skill(sid)) != row['record_hash']:
        raise ValueError('选择技能的伤害来源已变化，需重新核对')
    return row


def choice_specification(sid):
    from .choice_runtime import CONFIG as choice_config
    sid = battle_data.canonical_skill(sid).get('skill_id', sid)
    return _choice_specification(sid, choice_config.stat().st_mtime_ns)


def choice_damage_parameters(attacker, defender, sid, profile):
    """Read the execution configuration; unknown public predicates retain alternatives."""
    row = choice_specification(sid)
    if row is None:
        return None
    execution = attacker.get('_execution_context', {})
    option = execution.get('choice_option') if '_simulation_actor' in attacker else profile.get('choiceOption')
    if option is not None and (type(option) is not int or option not in (0, 1)):
        raise ValueError('选择伤害需要选项0或1')
    if '_simulation_actor' in attacker and option is None:
        raise ValueError('执行选择伤害缺少已提交的选项')
    response = execution.get('response_success') if '_simulation_actor' in attacker else profile.get('choiceResponse')
    slot = execution.get('selected_skill_slot') if '_simulation_actor' in attacker else profile.get('selectedSlot')
    if '_simulation_actor' not in attacker and slot is not None:
        slot -= 1
    from .rule_expressions import evaluate_condition
    state = {target: {key: pet.get(field) for key, field in
                     (('hp', 'currentHp'), ('max_hp', 'maxHp'), ('energy', 'energy'))
                     if type(pet.get(field)) is int}
             for target, pet in (('self', attacker), ('opponent', defender))}
    candidates = []
    for index in ((option,) if option is not None else (0, 1)):
        for operation in row['options'][index]:
            if operation['op'] not in ('damage', 'damage.sequence'):
                continue
            if 'when_response' in operation and type(response) is bool and response != operation['when_response']:
                continue
            if 'when' in operation:
                try:
                    if not evaluate_condition(operation['when'], state):
                        continue
                except ValueError:
                    pass  # Missing public HP keeps both source-defined alternatives.
            if 'when_carried_type' in operation:
                condition = operation['when_carried_type']
                pet = attacker if condition['target'] == 'self' else defender
                carried = pet.get('carriedSkillIds')
                if isinstance(carried, list) and len(carried) == 4:
                    present = any(battle_data.canonical_skill(mid).get('skill_id', mid)
                                  in row['carried_type_ids'][condition['type']] for mid in carried)
                    if present != condition['present']:
                        continue
            params = dict(operation['params'])
            params['preview_power_factors'] = [1]
            if 'power_factor_on_response' in operation:
                factor = operation['power_factor_on_response']
                params['preview_power_factors'] = [factor] if response is True else [1] if response is False else [1, factor]
            bonus = operation.get('power_if_slot')
            additions = [0]
            if bonus:
                additions = [bonus['amount']] if slot == bonus['slot'] else [0] if slot is not None else [0, bonus['amount']]
            candidates.extend({**params, 'power': params['power'] + add} for add in additions)
    if not candidates:
        raise ValueError('当前选择分支没有可确认的直接伤害')
    return candidates


@lru_cache(maxsize=2)
def _configuration(stamp):
    data = json.loads(CONFIG.read_text(encoding="utf-8"))
    if data.get("schema") != "reviewed-live-power-1":
        raise ValueError("实时威力配置格式不符")
    return data


@lru_cache(maxsize=256)
def _checked(sid, stamp):
    from .live_damage import _rules
    data = _configuration(stamp)
    alias = data.get("aliases", {}).get(str(sid))
    if alias:
        if canonical_hash(battle_data._skills().get(str(sid))) != alias["native_hash"]:
            raise ValueError(f"技能 {sid} 的实时威力别名来源已变化")
        sid = alias["skill_id"]
    row = data["skills"].get(str(sid))
    if row is None:
        return None
    catalog, rules = _rules()
    record_hash = None if row.get('native_only') else canonical_hash(rules.skill(sid))
    if (data["snapshot_id"] != catalog["snapshot_id"]
            or record_hash != row["record_hash"]
            or canonical_hash(battle_data._skills().get(str(sid))) != row["native_hash"]):
        raise ValueError(f"技能 {sid} 的实时威力来源已变化，需重新核对")
    response = row.get("response")
    if response and (canonical_hash(battle_data._skills().get(str(response["id"]))) != response["native_hash"]
                     or battle_data._response_bases().get(response["id"]) != {sid}):
        raise ValueError(f"技能 {sid} 的应对变体来源已变化")
    return row


def specification(sid):
    info = battle_data.canonical_skill(sid)
    row = _checked(info.get("skill_id", sid), CONFIG.stat().st_mtime_ns)
    if row and row.get("response", {}).get("id") == sid:
        return row["response"]
    return row


def response_variant(sid):
    row = _checked(sid, CONFIG.stat().st_mtime_ns)
    return (row or {}).get("response", {}).get("id")


def _hp_ratios(pet):
    hp, maximum = pet.get("currentHp"), pet.get("maxHp")
    if type(hp) in (int, float) and type(maximum) in (int, float) and maximum > 0 and 0 <= hp <= maximum:
        return [Fraction(str(hp)) / Fraction(str(maximum))]
    percent = pet.get("hpPercent")
    if type(percent) in (int, float) and 0 <= percent <= 100:
        # Display rounding is not calibrated; cover floor/round/ceil, never infer exact HP.
        return [Fraction(str(max(0, percent - 1))) / 100,
                Fraction(str(min(100, percent + 1))) / 100]
    raise ValueError("动态威力缺少当前生命或生命百分比")


def _energy(pet):
    value = pet.get("energy")
    if type(value) not in (int, float) or value < 0:
        raise ValueError("动态威力缺少当前能量")
    return value


def _missing_history(pet, kind):
    reason = pet.get('historyIncompleteReason') or '未取得完整开场及技能携带历史'
    observed = pet.get('responseSuccessCount')
    if kind == '应对' and type(observed) is int and observed >= 0:
        reason += f'；接入后该精灵已记录{observed}次应对成功，此前次数未知'
    return ValueError(f'{kind}历史不完整：{reason}，不能把缺失次数当作零')


def _stacks(pet, selector):
    from .live_modifiers import captured_buffs, _raw_buffs
    if "_simulation_actor" in pet:
        from .live_modifiers import canonical_buff_layers
        buffs = canonical_buff_layers(pet["_simulation_actor"])
    else:
        buffs = captured_buffs(pet)
    if "battleBuffs" not in pet and "buffs" not in pet:
        raise ValueError("动态威力缺少当前状态列表，不能视为零层")
    total = 0
    for buff in buffs:
        raw = _raw_buffs().get(str(buff.get("id")), {})
        matches = (selector.get("id") == buff.get("id") if "id" in selector else
                   selector["group"] in raw.get("buff_groupsigns", []) if "group" in selector else
                   selector.get("type") == raw.get("type"))
        if matches:
            layers = buff.get("layers")
            if type(layers) is not int or layers < 0:
                raise ValueError("动态威力的状态层数未知或无效")
            total += layers
    return total


@lru_cache(maxsize=640)
def _mechanism_program(sid, stamp):
    from . import mechanism_runtime as mechanisms
    from .live_damage import _rules
    row = next((r for r in mechanisms._configuration(stamp)['skills'] if r['skill_id'] == sid), None)
    if not row or not any(c['op'].startswith('damage.') or c['op'] == 'hits.flat'
                          or c.get('when') == 'opponent.switched_this_turn' for c in row['components']):
        return None
    record = _rules()[1].skill(sid)
    if canonical_hash(record) != row['record_hash'] or ('raw' in row and row['raw'] != record):
        raise ValueError('技能机制来源与当前图鉴不一致')
    return {'game_id': sid, 'mechanism_components': row['components'],
            'operations': mechanisms._operations(record, row)}


def _mechanism(sid):
    from . import mechanism_runtime as mechanisms
    return _mechanism_program(sid, mechanisms.CONFIG.stat().st_mtime_ns)


def entry_burst_powers(attacker, sid, profile):
    """Shared HUD/execution query for reviewed first-entry-action power additions."""
    from . import mechanism_runtime as mechanisms
    program = _mechanism(sid)
    if not program:
        return None
    terms = [c for c in program['mechanism_components'] if c['op'] == 'damage.power.add'
             and c.get('when') == 'entry.first_action' and c['target'] == 'self']
    if not terms:
        return None
    ops = program['operations']
    if (len(terms) != 1 or len(ops) != 1 or ops[0]['op'] not in ('damage', 'damage.sequence')
            or ops[0]['params']['power'] != profile['power'] or type(terms[0]['amount']) is not int):
        raise ValueError('迸发技能基础威力或来源已变化')
    program = {**program, 'mechanism_components': terms}
    first = attacker.get('_resolved_first_action')
    if '_simulation_actor' in attacker and type(first) is not bool:
        raise ValueError('Entry-burst execution requires explicit owned first-action state')
    if type(first) is not bool:
        count = attacker.get('entryActionCount')
        if count is not None and (type(count) is not int or count < 0):
            raise ValueError('HUD entry action count must be a nonnegative integer')
        first = count == 0 if count is not None else None
    options = (first,) if type(first) is bool else (False, True)
    return sorted({mechanisms._base(program, {}, {'mark_first_action': flag})['operations'][0]['params']['power']
                   for flag in options})


@lru_cache(maxsize=128)
def _order_condition_spec(sid, stamp):
    program = _mechanism_program(sid, stamp)
    components = (program or {}).get('mechanism_components', [])
    if (len(components) != 1 or components[0].get('op') not in ('damage.power', 'damage.hits')
            or components[0].get('when') not in ('action.first_attack', 'action.later_attack')):
        return None
    record = program['operations'][0]['params']
    term = components[0]
    if term['op'] == 'damage.power' and (term.get('target') != 'self' or type(term.get('factor')) is not int
            or type(term.get('denominator')) is not int or term['denominator'] <= 0):
        raise ValueError('先手威力倍率来源无效')
    if term['op'] == 'damage.hits' and (type(term.get('amount')) is not int or term['amount'] < 1):
        raise ValueError('条件连击次数来源无效')
    later = term['when'] == 'action.later_attack'
    return {**term, 'base_power': record['power'],
            'flag': '_resolved_later_attack' if later else '_resolved_first_attack',
            'labels': ('未后手', '后手') if later else ('未先手', '先手'),
            'condition': '本次攻击晚于敌方攻击' if later else '本次攻击先于敌方攻击'}


def order_condition_spec(sid):
    from . import mechanism_runtime as mechanisms
    sid = battle_data.canonical_skill(sid).get('skill_id', sid)
    row = _order_condition_spec(sid, mechanisms.CONFIG.stat().st_mtime_ns)
    if row is not None:
        return row
    from .live_growth import descriptor
    growth = descriptor(sid)
    if growth and growth['when'] == 'carried.action.first':
        return {'op': 'history.first_action', 'amount': growth['amount'],
                'flag': '_preview_round_first_action', 'labels': ('未先手', '先手'),
                'condition': '本次行动先于敌方行动，累计威力增加一次'}
    return None


def switch_condition(sid):
    program = _mechanism(sid)
    terms = [c for c in (program or {}).get('mechanism_components', [])
             if c.get('when') == 'opponent.switched_this_turn' and c['op'].startswith('damage.')]
    if terms:
        return {'flag': '_preview_switch', 'labels': ('未换宠', '换宠'), 'condition': '敌方本回合更换精灵',
                'program': {**program, 'mechanism_components': terms}}


def switch_profile(profile, condition, active):
    from . import mechanism_runtime as mechanisms
    resolved = mechanisms._base(condition['program'], {}, {'opponent_switched_this_turn': active})
    params = resolved['operations'][0]['params']
    result = {**profile, 'power': params['power'], 'hits': params.get('hits', 1)}
    if params.get('ignore_type_resistance') and 0 < profile['multiplier'] < 1:
        result.update(ignoreResistance=True, multiplier=1, combined=profile['stab'])
    return result


def response_hits(variant, base_hits):
    # The native response can repeat the base count even when the reviewed action replaces it.
    from . import mechanism_runtime as mechanisms
    sid = battle_data.canonical_skill(variant).get('skill_id')
    program = _mechanism(sid)
    if program and any(c['op'] == 'damage.hits' and c.get('when') == 'response.success'
                       for c in program['mechanism_components']):
        resolved = mechanisms._base(program, {}, {'response_success': True})
        return resolved['operations'][0]['params']['hits']
    return base_hits


@lru_cache(maxsize=2)
def _charged_response(stamp):
    from . import charge_runtime
    from .live_damage import _rules
    data = charge_runtime._configuration()
    row = next(r for r in data['skills'] if r['skill_id'] == 7100130)
    catalog, rules = _rules()
    if data['snapshot_id'] != catalog['snapshot_id'] or row['record_hash'] != canonical_hash(rules.skill(7100130)):
        raise ValueError('蓄力应对来源与当前图鉴不一致')
    term = next(c for c in row['components'] if c['op'] == 'damage.power.multiply' and c['when'] == 'response.success')
    return term['factor']


def response_profile(profile):
    if profile['skillId'] == 7100130:
        from . import charge_runtime
        return {**profile, 'power': profile['power'] * _charged_response(charge_runtime.CONFIG.stat().st_mtime_ns)}


def _slot_rule(data, sid):
    from .live_damage import _rules
    catalog, rules = _rules()
    row = data['skills'][str(sid)]
    if data['snapshot_id'] != catalog['snapshot_id'] or row['record_hash'] != canonical_hash(rules.skill(sid)):
        raise ValueError('技能规则与当前图鉴不匹配')
    return row


def _slot_bonus(sid):
    if not isinstance(sid, int) or sid // 10000 != 707:
        return None
    from . import mark_runtime as marks
    row = marks._configuration(marks.CONFIG.stat().st_mtime_ns)['skills'].get(str(sid))
    if row:
        for op in row['components']:
            if op['op'] == 'attack' and op.get('slot_bonus'):
                _slot_rule(marks._data(), sid)
                return op['slot_bonus']
    return None


def _slot_active(profile, bonus):
    slot = profile.get('selectedSlot')
    if type(slot) is int and 1 <= slot <= 4:
        return slot - 1 in bonus['slots']
    return None


def hit_slot_condition(profile):
    if profile.get('selectedSlot') in (1, 2, 3, 4):
        return None
    bonus = _slot_bonus(profile['skillId'])
    if bonus and bonus['hits']:
        labels = tuple('/'.join(str(i + 1) for i in range(4) if (i in bonus['slots']) == flag) + '号位'
                       for flag in (False, True))
        return {'flag': '_preview_slot_hits', 'labels': labels, 'condition': '技能位于' + labels[1]}


def _carried_slots(attacker, sid, profile):
    ids = attacker.get('carriedSkillIds')
    slot = profile.get('selectedSlot')
    if (attacker.get('side') == 1 or not isinstance(ids, list) or len(ids) != 4
            or type(slot) is not int or not 1 <= slot <= 4 or ids[slot - 1] != sid):
        return None
    return ids


def adjacent_bonus(attacker, sid, profile):
    from . import adjacent_power_aura_runtime as aura
    slots = _carried_slots(attacker, sid, profile)
    if not slots:
        return 0
    index = profile['selectedSlot'] - 1
    amount = 0
    if 7070250 in slots:
        _slot_rule(aura._data(), 7070250)
        amount = aura.modify_power({'skill_slots': slots}, 0, index)
    if 7070070 in slots:
        if attacker.get('skillUseHistoryComplete') is not True:
            raise _missing_history(attacker, '联动装置')
        grant = _slot_rule(aura._data(), 7070070)['components']['neighbor_grant']
        counts = attacker.get('neighborGrantCounts', {}).get(str(sid), [0, 0])
        amount += counts[0] * grant['amount'] + counts[1] * grant['response_amount']
    return amount


# Reviewed tables outside the original native power adapter. A changed BWIKI row must be rechecked.
_EXTRA_ROWS = {
    7060130: '850709371e81ceea9409c3f19c48823d2859ab52e93344b232aa11728f965f0d',
    7110240: '7cc1a70745b25a3cda55696851a9b011cf667c497dcc1b8ac681c1cc2b27a54d',
    7110350: 'a61737d8fa350e4a0cf52bf91e951a57ebb0f5320281e568c360491246273183',
    7140180: '2ef8aa19d18807fc5822ff6d9507f9008218659130b7a7f2bd44b59377a8ffde',
    7160150: '1c8d3cc0da6e25edf8802cdbc6bab8d991caa2cf43cff11c9cf899993ba968a2',
}


def _extra_skill(sid):
    from .live_damage import _rules
    catalog, rules = _rules()
    record = rules.skill(sid)
    if catalog['snapshot_id'] != '20261207T231521+0800' or canonical_hash(record) != _EXTRA_ROWS[sid]:
        raise ValueError('当前图鉴与技能补充规则来源不一致')
    return record


def cast_label(attacker, sid):
    if sid == 7110350:
        _extra_skill(sid)
        count = attacker.get('entryActionCount')
        return '每次（迸发两次）' if count is None else '每次（两次）' if count == 0 else '单次'
    if sid == 7110380:
        from . import user_skill_extensions as extensions
        _slot_rule(extensions.rules(), sid)
        count = attacker.get('departureCount')
        if type(count) is not int or count < 0 or not attacker.get('skillUseHistoryComplete'):
            return '每次（离场次数未知）'
        return f'每次（{extensions.releases_after_departures(count)}次）'
    if sid == 7100390:
        return '蓄力后'
    if sid == 7180140:
        if not _mechanism(sid):
            raise ValueError('灾厄的目标规则缺失')
        return '自伤'


def conditional_release(sid):
    if sid == 7110470:
        return ('未聚能', '已聚能', '自己已聚能至少一次', 30, 0)
    if sid == 7160440:
        return ('未触发', '已触发', '使敌方获得至少三次减益', 30, 0)
    if sid == 7170380:
        return ('未偷能', '已偷能', '偷取敌方能量至少一次', 0, 1)


def counter_skill(sid):
    if sid == 7140180:
        _extra_skill(sid)
        if (battle_data._response_bases().get(7140181) != {sid}
                or canonical_hash(battle_data._skills().get('7140181')) !=
                '53ce7102177319b3f6f9f52fa18fbac7f8cea577b8140bec7dc3b88f050dde8e'):
            raise ValueError('硬门应对伤害的原始来源已变化')
        return 7140181


def _refraction(attacker, profile):
    from .live_damage import _rules
    data = _extra_skill(7060130)
    slots = _carried_slots(attacker, 7060130, profile)
    if slots is None or not all(slots):
        raise ValueError('折射缺少完整的己方四槽系别')
    types = {_rules()[1].skill(mid)['type'] for mid in slots if mid != 7060130}
    values = {}
    for row in data['effect_details']['rows']:
        if row['label'] in types:
            for effect in row['effects']:
                if effect['target'] == '自身' and effect['label'] in ('技能威力', '连击次数'):
                    values[effect['label']] = int(effect['value'])
    return data['power'] + values.get('技能威力', 0), 1 + values.get('连击次数', 0)


def _weight_powers(attacker, defender):
    rows = _extra_skill(7160150)['effect_details']['rows']
    weights = [((p.get('physical') or {}).get('weight') or {}).get('raw') for p in (attacker, defender)]
    if any(type(w) is not int or w <= 0 for w in weights):
        raise ValueError('砂糖弹球缺少双方实测体重')
    diff = abs(weights[0] - weights[1])
    # BWIKI lists overlapping endpoints. Do not pick one bucket at an exact boundary.
    thresholds = (4000, 14000, 30000, 60000, 120000)
    indices = {sum(diff > n for n in thresholds), sum(diff >= n for n in thresholds)}
    return sorted(int(rows[i]['effects'][0]['value']) for i in indices)


def _cost_powers(attacker, sid, profile):
    from .live_damage import _rules
    costs = attacker.get('carriedSkillCosts')
    cost = None
    if _carried_slots(attacker, sid, profile) and isinstance(costs, list) and len(costs) == 4:
        cost = costs[profile['selectedSlot'] - 1]
    if cost is not None and (type(cost) is not int or cost < 0):
        raise ValueError('当前技能能耗无效')
    if sid == 7020440:
        params = _rules()[1].program(sid)['operations'][0]['params']
        if (params['condition'] != {'attribute': 'energy', 'comparison': 'eq', 'source_timing': 'after_use',
                                    'target': 'self', 'value': 0} or params['modifier']['kind'] != 'power_add'):
            raise ValueError('触底强击的剩余能量规则已变化')
        base, extra = params['power'], params['modifier']['amount']
        if cost is None or attacker.get('energy') is None:
            return [base, base + extra]
        return [base + extra if _energy(attacker) == cost else base]
    if cost is None:
        raise ValueError('技能威力取决于当前能耗，缺少对应槽位的实际能耗')
    from . import derived_power_runtime as derived
    row = _slot_rule(derived.rules(), sid)
    return [derived.power_at_cost(row, cost)]


def _history_count(attacker, sid, field):
    if attacker.get('skillUseHistoryComplete') is not True:
        raise _missing_history(attacker, '技能累计')
    slots = attacker.get('carriedSkillIds')
    if slots is not None and slots.count(sid) != 1:
        raise ValueError('累计技能缺少唯一的原始槽位')
    value = attacker.get(field)
    if isinstance(value, dict):
        value = value.get(str(sid), 0)
    if type(value) is not int or value < 0:
        raise _missing_history(attacker, '技能累计')
    return value


def _choice_growth(attacker, sid):
    from . import skill_history_runtime as history
    from .live_modifiers import _raw_buffs, _buff_bases
    terms = _slot_rule(history._data(), sid)['components']
    if not attacker.get('skillUseHistoryComplete') or not isinstance(attacker.get('skillUseCounts'), dict):
        raise _missing_history(attacker, '选择技能的累计威力或连击')
    uses = _history_count(attacker, sid, 'skillUseCounts')
    # Only positive, source-matched permanent buffs prove which upgrades were chosen.
    upgrades = {'power.add': 0, 'hits.add': 0}
    seen = 0
    for term in terms:
        bid = {(7021230, 'power.add'): 20641710, (7150360, 'power.add'): 20641690,
               (7150360, 'hits.add'): 20641700}[sid, term['op']]
        amount = _stacks(attacker, {'id': bid})
        if not amount:
            continue
        raw = _raw_buffs()[str(bid)]
        base = _buff_bases()[str(bid // 10)]
        params = [p['params'] for p in base['buffbase_param']]
        expected = [[1], [1], [term['amount']]] if term['op'] == 'power.add' else [[3], [0], [21080050]]
        if (raw['buff_base_ids'] != [bid // 10] or base['buffbase_order'] != 64
                or params[:5] != [[7], [sid], *expected] or amount > raw['add_max']):
            raise ValueError('选择技能的强化来源与当前图鉴不匹配')
        upgrades[term['op']] += amount * term['amount']
        seen += amount
    if seen > uses or (uses and not seen) or (sid == 7150360 and seen != uses):
        raise ValueError('选择技能的历史与强化层数不完整，不能按初始值代算')
    return upgrades


def _history_power(attacker, sid, profile):
    from . import skill_history_runtime as history
    terms = _slot_rule(history._data(), sid)['components']
    term = next(t for t in terms if t['op'] in ('power.multiply', 'power.add'))
    if term['when'] == 'carried.other_type.use' and term['op'] == 'power.multiply':
        if attacker.get('skillUseHistoryComplete') is not True:
            raise _missing_history(attacker, '其他火系技能')
        types = attacker.get('skillTypeUseCounts')
        if not isinstance(types, dict):
            raise _missing_history(attacker, '其他火系技能')
        counts = [v.get(term['type'], 0) for k, v in types.items() if k != str(term['excluded_skill_id'])]
        if any(type(n) is not int or n < 0 for n in counts):
            raise ValueError('火系技能使用记录无效')
        count = sum(counts)
    else:
        field = {'carried.direct_defeat': 'directDefeats', 'this_skill.direct_defeat': 'skillDefeats',
                 'round.end.armed': 'waterWaveRounds', 'carried.other_type.use': 'fireUsesSinceWarm',
                 'carried.received_attack': 'resistedAttacks'}[term['when']]
        count = _history_count(attacker, sid, field)
    power = profile['power']
    if term['op'] == 'power.multiply':
        try:
            value = power * float(term['factor']) ** count
        except OverflowError as error:
            raise ValueError('累计威力超出可计算范围') from error
        if not math.isfinite(value):
            raise ValueError('累计威力超出可计算范围')
        return value
    return power + term['amount'] * count


def _adjacent_power(attacker, defender, sid, profile):
    from . import adjacent_power_runtime as adjacent
    from .live_damage import _effective_base, _skill_damage_profile, _rules
    from .live_modifiers import damage_profile
    slots = _carried_slots(attacker, sid, profile)
    slot = profile.get('selectedSlot')
    if not slots or slot not in (2, 3):
        raise ValueError('缺少已确认的左右技能，不能假定首尾相邻')
    data = adjacent._data(adjacent.CONFIG.stat().st_mtime_ns)
    spec = _slot_rule(data, sid)['component']
    powers = []
    for pos in (slot - 1, slot + 1):
        mid = slots[pos - 1]
        record = _rules()[1].skill(mid) if mid else None
        if not record or str(mid) in data['skills'] or choice_specification(mid):
            raise ValueError('相邻技能威力未知、相互依赖或尚未选择分支')
        if record['kind'] in ('status', 'defense'):
            powers.append(0)
            continue
        neighbor = _skill_damage_profile(mid, _effective_base(attacker), _effective_base(defender))
        if neighbor.get('reason'):
            raise ValueError(neighbor['reason'])
        low, high = damage_profile(attacker, defender, mid, {**neighbor, 'skillId': mid, 'selectedSlot': pos})['powerRange']
        if low != high:
            raise ValueError('相邻技能当前威力尚未确定')
        powers.append(low)
    return adjacent._intrinsic(spec, *powers)


def source_power(attacker, defender, sid, profile):
    """Return possible intrinsic powers and final damage factors without mutation."""
    spec = specification(sid)
    components = (spec or {}).get("components", [])
    rule = profile.get("damageRule")
    live = '_simulation_actor' not in attacker
    if live and sid == 7110240:
        _extra_skill(sid)
        if attacker.get('entryActionCount') in (None, 0):
            raise ValueError('雷暴首次行动需要确认继承的迸发种类及效果')
    if live and sid == 7100140:
        raise ValueError('怨力打击需确认蓄力期间是否受击及对方当时的有效威力')
    if live and sid in (7100390, 7110470, 7160440, 7170380) and profile.get('_release_projection'):
        return [profile['power']], [1]
    if live and sid in (7130100, 7130130):
        from . import mark_runtime, random_devotion_runtime
        term = _slot_rule(mark_runtime._data(), sid)['components'][0]
        pool = random_devotion_runtime.rules()['pool']
        bid = next(row['enhancement_buff_id'] for row in pool if row['enhancement'] == 'power')
        if not term.get('devotion_consumer'):
            raise ValueError('奉献目标与技能不匹配')
        return [profile['power'] + mark_runtime.devotion_power(_stacks(attacker, {'id': bid}))], [1]
    if live and sid == 7160150:
        return _weight_powers(attacker, defender), [1]
    if live and sid == 7060130:
        return [_refraction(attacker, profile)[0]], [1]
    if live and sid in (7040210, 7040250, 7040620, 7040690, 7050300, 7070280):
        return [_history_power(attacker, sid, profile)], [1]
    if live and sid == 7170120:
        from . import mechanism_runtime as mechanisms
        state = {'opponent': {'energy': _energy(defender)}}
        resolved = mechanisms._base(_mechanism(sid), state, {})
        return [resolved['operations'][0]['params']['power']], [1]
    if live and sid in (7020440, 7021150, 7050390, 7050480):
        return _cost_powers(attacker, sid, profile), [1]
    if live and sid in (7020430, 7020580):
        from . import action_field_runtime
        term = _slot_rule(action_field_runtime.rules(), sid)['component']
        last = attacker.get('lastMoveRound')
        turn = attacker.get('liveContext', {}).get('turn')
        if type(turn) is not int or not attacker.get('skillUseHistoryComplete'):
            raise _missing_history(attacker, '上回合行动')
        previous = turn if last == turn else turn - 1
        field = 'statusRounds' if term['previous_turn'] == 'status' else 'responseRounds'
        if previous > 0 and not isinstance(attacker.get(field), list):
            raise _missing_history(attacker, '上回合行动')
        return [profile['power'] + (term['power_add'] if previous in attacker.get(field, []) else 0)], [1]
    if live and sid == 7030610:
        # Its switch condition restores energy only. It does not change attack power.
        if any(c['op'] != 'energy.restore' for c in _mechanism(sid)['mechanism_components']):
            raise ValueError('针刺射击的换宠效果已变化')
        return [profile['power']], [1]
    if live and rule == 24 and sid in (7070030, 7070200):
        return [_adjacent_power(attacker, defender, sid, profile)], [1]
    if rule == 35 and not components:
        raise ValueError("体重/体重差威力的单位及分档阈值尚未核对，不能按实验档宽估计")
    if rule not in (None, 0, 15, 38) and not components:
        raise ValueError(f"动态伤害规则 {rule} 缺少可核对的当前参数，不能按首项威力代算")
    powers, factors = entry_burst_powers(attacker, sid, profile) or [profile["power"]], [1]
    if live and not any(c['op'] == 'slot' for c in components):
        bonus = _slot_bonus(sid)
        if bonus and bonus['power']:
            active = _slot_active(profile, bonus)
            additions = [0, bonus['power']] if active is None else [bonus['power'] if active else 0]
            powers = sorted({p + add for p in powers for add in additions})
    if live and sid == 7070020:
        from . import skill_history_runtime as history
        moves = attacker.get('gearMoveCount')
        if type(moves) is not int or moves < 0 or attacker.get('skillUseHistoryComplete') is not True:
            raise _missing_history(attacker, '齿轮扭矩换位')
        terms = _slot_rule(history._data(), sid)['components']
        growth = next(t for t in terms if t['when'] == 'slot.moved.armed' and t['op'] == 'power.add')
        powers = [p + moves * growth['amount'] for p in powers]
    order = order_condition_spec(sid) if live else None
    if order and order['op'] == 'damage.power':
        if profile['power'] != order['base_power']:
            raise ValueError('先手威力必须从已核对的基础威力开始')
        first = attacker.get(order['flag'])
        options = (first,) if type(first) is bool else (False, True)
        # Preserve fractional power, as the existing HUD percentage-power path does.
        powers = sorted({float(Fraction(str(p)) * (Fraction(order['factor'], order['denominator']) if flag else 1))
                         for p in powers for flag in options})
    from .live_growth import additions as recovered_additions, descriptor as growth_descriptor
    recovered = recovered_additions(attacker, sid)
    if recovered is not None:
        # This substitutes only the source-defined intrinsic growth component.
        if any(c['op'] not in {'entry_history', 'carried_type_history', 'response_history',
                              'previous_no_attack_history', 'per_use'} for c in components):
            raise ValueError('复合累计技能尚不能独立替换历史项')
        extra = order['amount'] if order and order['op'] == 'history.first_action' and attacker.get(order['flag']) is True else 0
        return sorted({power + add + extra for power in powers for add in recovered}), factors
    growth = growth_descriptor(sid)
    issue = attacker.get('powerHistoryIssues', {}).get(str((growth or {}).get('skill_id')))
    if growth and issue and attacker.get('skillUseHistoryComplete') is not True:
        raise ValueError('累计次数尚未确认：' + issue)
    if growth and growth['when'] == 'carried.action.first' and '_simulation_actor' not in attacker:
        raise _missing_history(attacker, '先于敌方行动的累计')
    choices = choice_damage_parameters(attacker, defender, sid, profile)
    if choices is not None:
        from . import skill_history_runtime as history
        canonical = battle_data.canonical_skill(sid).get('skill_id', sid)
        bonus = 0
        if live and history._data()['skills'].get(str(canonical), {}).get('components'):
            bonus = _choice_growth(attacker, canonical)['power.add']
        if any(p['kind'] != profile['kind'] or p['type'] != profile['skillType'] for p in choices):
            raise ValueError('选择分支的伤害类型与当前技能不符')
        powers = sorted({p['power'] + bonus for p in choices})
    for component in components:
        op = component["op"]
        pet = attacker if component.get("target") == "self" else defender
        additions = [0]
        if op == "hp_steps":
            step = component["step_bp"]
            if type(step) is not int or step <= 0:
                raise ValueError("生命威力步长无效")
            additions = [int((1 - ratio) * 10000 // step) * component["add"] for ratio in _hp_ratios(pet)]
        elif op in ("entry_history", "carried_type_history", "response_history", "distinct_type_history"):
            from . import skill_history_runtime as history
            canonical = battle_data.canonical_skill(sid).get("skill_id", sid)
            row = history._data()["skills"].get(str(canonical), {})
            terms = row.get("components", [])
            trigger = {'entry_history': 'member.enter', 'carried_type_history': 'carried.other_type.use',
                       'response_history': 'carried.response.success',
                       'distinct_type_history': 'carried.distinct_other_type.use'}[op]
            if (row.get("record_hash") != spec["record_hash"] or len(terms) != 1
                    or terms[0].get("when") != trigger or terms[0].get("op") != "power.add"):
                raise ValueError("累计威力缺少一致的共享技能历史配置")
            if "_simulation_actor" in attacker:
                resolved = attacker.get("_execution_context", {}).get("skill_history_power")
                if not resolved or resolved.get("skill_id") != canonical:
                    raise ValueError("累计威力缺少当前原始槽位的完整来源历史")
                # The shared history replay applies this once in live_modifiers.
                continue
            if op == 'distinct_type_history':
                observed = attacker.get('skillTypeUseCounts', {})
                if not isinstance(observed, dict) or any(not isinstance(types, dict) for types in observed.values()):
                    raise ValueError('不同属性技能使用历史格式无效')
                allowed = {name + '系' for name in battle_data.TYPE_CODES} - {terms[0]['excluded_type']}
                seen = set()
                for types in observed.values():
                    for kind, n in types.items():
                        if type(n) is not int or n < 0 or kind not in allowed | {terms[0]['excluded_type']}:
                            raise ValueError('不同属性技能使用历史含未知属性或无效次数')
                        if n and kind in allowed:
                            seen.add(kind)
                carried = attacker.get('carriedSkillIds')
                complete = attacker.get('skillUseHistoryComplete') is True
                if carried is not None:
                    if (not isinstance(carried, list) or len(carried) != 4
                            or any(type(mid) is not int or mid < 0 for mid in carried)):
                        raise ValueError('当前真实携带技能必须保留四个有序槽位')
                    carried = [battle_data.canonical_skill(mid).get('skill_id', mid) if mid else 0 for mid in carried]
                    if canonical not in carried:
                        raise ValueError('累计威力技能不在已确认的原始携带槽位，需核对技能替换历史')
                if complete:
                    counts = [len(seen)] if carried is not None else [0, len(seen)]
                else:
                    if carried is None:
                        raise ValueError('缺少当前真实四槽配招，不能按全部属性猜测过曝上界')
                    from . import weather_runtime
                    carried_types = set()
                    for mid in carried:
                        if not mid:
                            continue
                        info = battle_data.canonical_skill(mid)
                        if info.get('skill_id') == canonical:
                            continue
                        skill_type = next((name + '系' for name, code in battle_data.TYPE_CODES.items()
                                           if code == info.get('type_code')), None)
                        skill_type = weather_runtime.resolved_skill_type(
                            attacker.get('liveContext', {}).get('weather'), info.get('skill_id', mid), skill_type)
                        if skill_type not in allowed | {terms[0]['excluded_type']}:
                            raise ValueError('当前携带技能属性未确认，不能可靠估计过曝上界')
                        if skill_type in allowed:
                            carried_types.add(skill_type)
                    if not seen.issubset(carried_types):
                        raise ValueError('已确认的本人属性历史超出当前配招，不能用当前配招覆盖真实累计')
                    counts = [len(seen), len(carried_types)]
                additions = [n * terms[0]['amount'] for n in counts]
            elif op == 'entry_history':
                count = attacker.get("entryCount")
                if attacker.get("entryHistoryComplete") is not True or type(count) is not int or count < 0:
                    raise _missing_history(attacker, '入场')
            elif op == 'response_history':
                count = attacker.get('responseSuccessCount')
                if attacker.get('responseHistoryComplete') is not True or type(count) is not int or count < 0:
                    raise _missing_history(attacker, '应对')
            else:
                observed = attacker.get('skillTypeUseCounts')
                if attacker.get('skillUseHistoryComplete') is not True or not isinstance(observed, dict):
                    raise _missing_history(attacker, '属性技能使用')
                if any(not isinstance(types, dict) for types in observed.values()):
                    raise ValueError('属性技能使用历史格式无效')
                counts = [types.get(terms[0]['type'], 0) for mid, types in observed.items()
                          if int(mid) != terms[0]['excluded_skill_id']]
                if any(type(n) is not int or n < 0 for n in counts):
                    raise ValueError('属性技能使用次数无效')
                count = sum(counts)
            if op != 'distinct_type_history':
                carried = attacker.get("carriedSkillIds")
                if carried is not None and canonical not in carried:
                    raise ValueError("累计威力技能不在已确认的原始携带槽位，需核对技能替换历史")
                # Enemy carried history is hidden; acquiring a skill after entry is possible.
                counts = [count] if carried is not None else [0, count]
                additions = [value * terms[0]["amount"] for value in counts]
        elif op == "previous_no_attack_history":
            from . import skill_history_runtime as history
            canonical = battle_data.canonical_skill(sid).get("skill_id", sid)
            row = history._data()["skills"].get(str(canonical), {})
            if (row.get("record_hash") != spec["record_hash"] or row.get("components") !=
                    [{"when": "after.use.no_previous_attack", "op": "power.add", "amount": component["add"]}]):
                raise ValueError("上回合条件威力缺少一致的共享历史配置")
            if "_simulation_actor" in attacker:
                resolved = attacker.get("_execution_context", {}).get("skill_history_power")
                if not resolved or resolved.get("skill_id") != canonical:
                    raise ValueError("条件累计威力缺少当前原始槽位的完整来源历史")
                continue
            if attacker.get("skillUseHistoryComplete") is not True:
                raise _missing_history(attacker, "上回合未攻击时施放的累计")
            count = attacker.get("conditionalPowerCounts", {}).get(str(canonical), 0)
            if type(count) is not int or count < 0:
                raise ValueError("条件累计使用次数无效")
            carried = attacker.get("carriedSkillIds")
            if carried is not None and carried.count(canonical) != 1:
                raise ValueError("条件累计威力无法匹配唯一的当前携带槽位")
            turn = attacker.get("liveContext", {}).get("turn")
            rounds = attacker.get("observedAttackRounds")
            if type(turn) is not int or not isinstance(rounds, list):
                raise ValueError("绵里藏针缺少当前回合或本人攻击记录")
            # Once this pet has acted, HUD previews its next turn; hit inversion clears lastMoveRound.
            if attacker.get("lastMoveRound") == turn:
                turn += 1
            current_bonus = history.conditional_power_bonus(canonical, turn - 1 in rounds)
            additions = [n * component["add"] + current_bonus for n in ([count] if carried is not None else [0, count])]
        elif op == "per_use":
            if "_simulation_actor" in attacker:
                terms = attacker.get("_execution_context", {}).get("skill_history_power")
                if not terms or terms.get("skill_id") != battle_data.canonical_skill(sid).get("skill_id", sid):
                    raise ValueError("累计技能威力缺少当前原始槽位的完整来源历史")
                # Applied once below by the shared history replay, not a synthetic use count.
                continue
            if attacker.get("skillUseHistoryComplete") is not True:
                raise _missing_history(attacker, '累计技能使用')
            canonical = battle_data.canonical_skill(sid).get("skill_id", sid)
            count = attacker.get("skillUseCounts", {}).get(str(canonical), 0)
            if type(count) is not int or count < 0:
                raise ValueError("累计技能使用次数无效")
            if (attacker.get("carriedSkillIds") or []).count(canonical) > 1:
                raise ValueError("重复技能槽的累计威力历史不能唯一匹配")
            additions = [count * component["add"]]
        elif op == "hp_above":
            additions = [component["add"] if ratio * 100 > component["percent"] else 0 for ratio in _hp_ratios(pet)]
        elif op in ("per_stack", "if_buff"):
            count = _stacks(pet, component["selector"])
            additions = [component["add"] * (count if op == "per_stack" else int(count > 0))]
        elif op == "mixed_blood_damage":
            from .live_modifiers import actor
            from .trait_runtime import bloodline_relation
            current = actor(pet)
            declared = [current.get("bloodline_id"), current.get("bloodId"),
                        current.get("original_configuration", {}).get("bloodline_id")]
            if all(value in (None, 0) for value in declared):
                alternatives = [False, True]
            else:
                alternatives = [bloodline_relation(current)["mixed"]]
            factors = sorted({factor * (Fraction(*component["damage_factor"]) if active else 1)
                              for factor in factors for active in alternatives})
        elif op == "cute_gain_on_cast":
            gains = attacker.get("_execution_context", {}).get("cute_cast_gains")
            if gains is not None:
                if not isinstance(gains, dict) or type(gains.get("self")) is not bool:
                    raise ValueError("萌化增伤需要本次施放的明确获得结果")
                active = gains["self"]
            else:
                stage = battle_data.pet_stage_info(pet.get("petBaseId")).get("stage")
                trait = pet.get("effectiveTraitId", pet.get("_simulation_actor", {}).get("trait_id"))
                if type(stage) is not int:
                    raise ValueError("萌化条件增伤需要当前精灵的明确阶段")
                active = stage > 1 or trait == 200182
            additions = [component["add"] if active else 0]
        elif op == "per_energy":
            additions = [_energy(pet) * component["add"]]
        elif op == 'countered_power':
            values = profile.get('counteredPowers')
            if (not isinstance(values, list) or not values or
                    any(type(v) not in (int, float) or not 0 <= v < float('inf') for v in values)):
                raise ValueError('听桥需要已选择的被应对技能威力，不能按默认威力代算')
            powers = sorted(set(values))
        elif op == "energy_table":
            if "_simulation_actor" in attacker and "energyBeforeCast" not in pet:
                raise ValueError("能量档位需要扣费前 energy_before_cast，不能从付款后能量反推")
            energy = _energy({"energy": pet["energyBeforeCast"]}) if "energyBeforeCast" in pet else _energy(pet)
            if type(energy) is not int:
                raise ValueError("能量档位需要当前非负整数能量")
            if energy >= len(component["powers"]):
                if component.get("overflow") != "clamp_to_last_user_confirmed":
                    raise ValueError("当前能量超出已核对威力表且缺少溢出规则")
                energy = len(component["powers"]) - 1
            powers = [component["powers"][energy]]
        elif op == "if_energy":
            energy = _energy(pet)
            active = energy <= component["value"] if component["comparison"] == "le" else energy == component["value"]
            factors = [v * (component["damage_factor"] if active else 1) for v in factors]
        elif op == "slot":
            slot = profile.get("selectedSlot")
            additions = [component["add"] if slot in component["slots"] else 0] if slot in (1, 2, 3, 4) else [0, component["add"]]
        elif op == "per_fainted":
            context = attacker.get("liveContext", {})
            roster = context.get("rosters", {}).get(component["target"])
            if "faintedCounts" not in context and (not roster or len(roster) != 6 and "_simulation_actor" not in attacker):
                raise ValueError("动态威力缺少完整队伍力竭情况")
            from lab.trait_runtime import party_fainted_count
            member = {"trait_team_roster": context.get("rosters", {})}
            if "faintedCounts" in context:
                member["trait_team_fainted_counts"] = context["faintedCounts"]
            additions = [party_fainted_count(member, (component["target"],)) * component["add"]]
        elif op == "carried_cost_sum":
            costs = pet.get("carriedSkillCosts")
            if not isinstance(costs, list) or len(costs) != 4 or any(type(c) is not int or c < 0 for c in costs):
                raise ValueError("动态威力缺少敌方四槽当前能耗，不能把未观测技能补零")
            powers = [sum(costs) * component["factor"]]
        else:
            raise ValueError(f"未知实时威力组件 {op}")
        powers = sorted({max(0, power + add) for power in powers for add in additions})
    return powers, factors


def resolved_hits(attacker, profile, defender=None):
    hits = _intrinsic_hits(attacker, profile, defender)
    if '_simulation_actor' in attacker:
        return hits
    from .live_modifiers import captured_buffs, _buff_bases, _raw_buffs
    from .mechanism_runtime import scaled_hits
    from .live_damage import _rules
    sid = battle_data.canonical_skill(profile.get('skillId')).get('skill_id')
    flat = percent = 0
    for buff in captured_buffs(attacker):
        for base_id in _raw_buffs().get(str(buff.get('id')), {}).get('buff_base_ids', []):
            base = _buff_bases().get(str(base_id), {})
            if base.get('buffbase_order') != 45:
                continue
            amount, targets, scaling, fixed = [p['params'] for p in base['buffbase_param']]
            # Skill-specific listeners (e.g. 乘胜追击) are already replayed from cast history.
            if targets != [0] and not (sid in (7130100, 7130130) and sid in targets):
                continue
            if hits == 1 and sid != 7060130:
                from .skill_hits import base_hits, SOURCE_PARSED
                if base_hits(_rules()[0], sid)[1] != SOURCE_PARSED and sid != 7130160:
                    continue
            layers = buff.get('layers')
            if type(layers) is not int or layers < 0:
                raise ValueError('连击修正层数未确认')
            if not layers:
                continue
            if fixed != [0]:
                if buff.get('id') == 28930003 and amount == [2]:
                    return 2
                raise ValueError('固定连击修正尚未核对')
            if scaling == [1]:
                percent += amount[0] * layers
            elif scaling == [0]:
                flat += amount[0] * layers
            else:
                raise ValueError('连击修正方式未确认')
    return scaled_hits(hits, flat, percent)


def _intrinsic_hits(attacker, profile, defender):
    """Dynamic hits are counted before scaling per-hit estimates and references."""
    sid = battle_data.canonical_skill(profile.get("skillId")).get("skill_id", profile.get("skillId"))
    order = order_condition_spec(sid) if '_simulation_actor' not in attacker else None
    if order and order['op'] == 'damage.hits':
        flag = attacker.get(order['flag'])
        if type(flag) is not bool:
            raise ValueError('连击数依赖出手顺序，请分别试算')
        return order['amount'] if flag else profile['hits']
    if '_simulation_actor' not in attacker:
        bonus = _slot_bonus(sid)
        if bonus and bonus['hits']:
            active = _slot_active(profile, bonus)
            if active is None:
                active = attacker.get('_preview_slot_hits')
            if type(active) is not bool:
                raise ValueError('连击数依赖技能位置，请分别试算')
            return profile['hits'] + (bonus['hits'] if active else 0)
        if sid in (7020510, 7030450, 7140270, 7180340):
            if sid == 7140270:
                from . import skill_history_runtime as history
                term = _slot_rule(history._data(), sid)['components'][0]
                count = _history_count(attacker, sid, 'responseSuccessCount')
            else:
                term = _mechanism(sid)['mechanism_components'][0]
                count = _history_count(attacker, sid, 'skillDefeats' if sid == 7180340 else 'skillUseCounts')
            return profile['hits'] + term['amount'] * count
        if sid in (7180110, 7120280):
            from . import mechanism_runtime as mechanisms
            if sid == 7180110:
                ratios = _hp_ratios(attacker)
                if len({ratio < Fraction(1, 2) for ratio in ratios}) != 1:
                    raise ValueError('当前生命区间跨越半血条件')
                state = {'self': {'hp': ratios[0], 'max_hp': 1}}
            else:
                from .modifier_ledger import status_info
                poison = _stacks(defender or {}, {'id': status_info('poison')['buff_id']})
                state = {'opponent': {'statuses': {'poison': poison}}}
            resolved = mechanisms._base(_mechanism(sid), state, {})
            return resolved['operations'][0]['params']['hits']
        if sid == 7150360:
            return profile['hits'] + _choice_growth(attacker, sid)['hits.add']
        if sid == 7060130:
            return _refraction(attacker, profile)[1]
        if sid == 7190260:
            from . import mark_runtime
            from .live_modifiers import _mark_specs
            term = _slot_rule(mark_runtime._data(), sid)['components'][0]
            if not defender or ('battleBuffs' not in defender and 'buffs' not in defender):
                raise ValueError('多维击打缺少敌方当前印记')
            layers = sum(n for n, spec in _mark_specs(defender).values() if spec['mark_id'] == 1035)
            return term['hits'] + term['hits_per_star_layer'] * layers
        if sid == 7130160:
            if not _mechanism(sid):
                raise ValueError('虫鸣的队伍规则缺失')
            count = attacker.get('liveContext', {}).get('chorusCount')
            if attacker.get('side') == 1 or type(count) is not int or count < 1:
                raise ValueError('虫鸣需要已确认的己方全队携带数')
            return count
    if sid != 7160280:
        return profile["hits"]
    from lab.cute_runtime import _data, alive_party_layers
    from .live_damage import _rules
    row = _data()["skills"][str(sid)]
    if canonical_hash(_rules()[1].skill(sid)) != row["record_hash"]:
        raise ValueError("Moonlight source changed")
    rosters = attacker.get("liveContext", {}).get("rosters")
    return row["base_hits"] + alive_party_layers({"trait_team_roster": rosters}) * row["hits_per_alive_cute_layer"]
