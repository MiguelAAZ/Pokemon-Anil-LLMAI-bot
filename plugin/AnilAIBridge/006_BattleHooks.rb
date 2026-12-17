#===============================================================================
# Anil AI Bridge - Battle Hooks & Serializer
#===============================================================================

module AnilAIBridge
  @current_battle = nil
  @current_battle_scene = nil
  @battle_phase = "idle"
  @battle_active_idx = 0
  @battle_can_cancel = false

  def self.set_battle(battle, scene)
    @current_battle = battle
    @current_battle_scene = scene
    @battle_phase = "animating"
    @battle_active_idx = 0
    @battle_can_cancel = false
  end

  def self.clear_battle
    @current_battle = nil
    @current_battle_scene = nil
    @battle_phase = "idle"
    @battle_active_idx = 0
    @battle_can_cancel = false
  end

  def self.set_battle_phase(phase, idx_battler = nil, can_cancel = nil)
    @battle_phase = phase.to_s
    @battle_active_idx = idx_battler.to_i unless idx_battler.nil?
    @battle_can_cancel = !!can_cancel unless can_cancel.nil?
  end

  def self.serialize_battler(battler, include_moves = false)
    return nil if battler.nil?
    types = (battler.pbTypes(true) rescue battler.types || []).compact.map(&:to_s)
    stages = {}
    if battler.respond_to?(:stages) && battler.stages.is_a?(Hash)
      battler.stages.each do |k, v|
        stages[k.to_s] = v.to_i if v.to_i != 0
      end
    end
    hp = battler.hp.to_i
    total_hp = [battler.totalhp.to_i, 1].max
    data = {
      "index"    => battler.index.to_i,
      "name"     => battler.name.to_s,
      "species"  => battler.species.to_s,
      "level"    => battler.level.to_i,
      "hp"       => hp,
      "total_hp" => total_hp,
      "hp_pct"   => ((hp * 100.0) / total_hp).round(1),
      "types"    => types,
      "status"   => (battler.status.to_s rescue "NONE"),
      "fainted"  => (battler.fainted? rescue (hp <= 0)),
      "stages"   => stages,
      "ability"  => (battler.ability_id.to_s rescue ""),
      "item"     => (battler.item_id.to_s rescue "")
    }
    if include_moves && battler.respond_to?(:moves) && battler.moves
      moves = []
      battler.moves.each_with_index do |mv, slot|
        next if mv.nil? || (mv.respond_to?(:id) && mv.id.nil?)
        cat = if (mv.physicalMove? rescue false)
                "physical"
              elsif (mv.specialMove? rescue false)
                "special"
              else
                "status"
              end
        moves << {
          "slot"     => slot,
          "id"       => mv.id.to_s,
          "name"     => (mv.name.to_s rescue mv.id.to_s),
          "type"     => (mv.type.to_s rescue "NORMAL"),
          "category" => cat,
          "power"    => (mv.baseDamage.to_i rescue 0),
          "accuracy" => (mv.accuracy.to_i rescue 0),
          "pp"       => (mv.pp.to_i rescue 0),
          "total_pp" => (mv.total_pp.to_i rescue 0)
        }
      end
      data["moves"] = moves
    end
    data
  end

  def self.battle_cursor_index
    return 0 unless @current_battle_scene && @current_battle_scene.respond_to?(:sprites)
    sprites = @current_battle_scene.sprites
    return 0 unless sprites
    if @battle_phase == "command_menu" && sprites["commandWindow"]
      return sprites["commandWindow"].index.to_i rescue 0
    elsif @battle_phase == "fight_menu" && sprites["fightWindow"]
      return sprites["fightWindow"].index.to_i rescue 0
    end
    0
  rescue Exception
    0
  end

  def self.serialize_battle
    if @current_battle && !($game_temp&.in_battle) && defined?(Scene_Map) && $scene.is_a?(Scene_Map)
      clear_battle
    end
    if @current_battle.nil?
      return nil unless detect_mode == "battle"
      return {
        "in_battle"       => true,
        "phase"           => "animating",
        "scene"           => ($scene ? $scene.class.name : nil),
        "wild"            => false,
        "trainer"         => false,
        "turn_count"      => 0,
        "active_idx"      => 0,
        "can_cancel"      => false,
        "cursor_index"    => 0,
        "player_active"   => [],
        "opponent_active" => []
      }
    end

    player_active = []
    opponent_active = []
    (@current_battle.battlers || []).each_with_index do |b, idx|
      next if b.nil?
      fainted = (b.fainted? rescue (b.hp.to_i <= 0))
      next if fainted
      if idx.even?
        player_active << serialize_battler(b, true)
      else
        opponent_active << serialize_battler(b, false)
      end
    end

    phase_out = @battle_phase
    if respond_to?(:current_modal) && current_modal && current_modal[:type] == "bag_menu"
      phase_out = "bag_menu"
    end

    {
      "in_battle"       => true,
      "phase"           => phase_out,
      "scene"           => ($scene ? $scene.class.name : nil),
      "wild"            => (@current_battle.wildBattle? rescue false),
      "trainer"         => (@current_battle.trainerBattle? rescue false),
      "turn_count"      => (@current_battle.turnCount.to_i rescue 0),
      "active_idx"      => @battle_active_idx,
      "can_cancel"      => @battle_can_cancel,
      "cursor_index"    => battle_cursor_index,
      "player_active"   => player_active,
      "opponent_active" => opponent_active
    }
  end
end

if defined?(Battle::Scene)
  class Battle::Scene
    unless method_defined?(:anil_ai_orig_pbStartBattle)
      alias anil_ai_orig_pbStartBattle pbStartBattle
      def pbStartBattle(battle)
        AnilAIBridge.set_battle(battle, self)
        anil_ai_orig_pbStartBattle(battle)
      end
    end

    unless method_defined?(:anil_ai_orig_pbEndBattle)
      alias anil_ai_orig_pbEndBattle pbEndBattle
      def pbEndBattle(result)
        anil_ai_orig_pbEndBattle(result)
      ensure
        AnilAIBridge.clear_battle
      end
    end

    unless method_defined?(:anil_ai_orig_pbCommandMenuEx)
      alias anil_ai_orig_pbCommandMenuEx pbCommandMenuEx
      def pbCommandMenuEx(idxBattler, texts, mode = 0)
        AnilAIBridge.set_battle_phase("command_menu", idxBattler, mode == 1)
        anil_ai_orig_pbCommandMenuEx(idxBattler, texts, mode)
      ensure
        AnilAIBridge.set_battle_phase("animating", idxBattler, false)
      end
    end

    unless method_defined?(:anil_ai_orig_pbFightMenu)
      alias anil_ai_orig_pbFightMenu pbFightMenu
      def pbFightMenu(idxBattler, megaEvoPossible = false, &block)
        AnilAIBridge.set_battle_phase("fight_menu", idxBattler, true)
        anil_ai_orig_pbFightMenu(idxBattler, megaEvoPossible, &block)
      ensure
        AnilAIBridge.set_battle_phase("animating", idxBattler, false)
      end
    end

    unless method_defined?(:anil_ai_orig_pbPartyScreen)
      alias anil_ai_orig_pbPartyScreen pbPartyScreen
      def pbPartyScreen(idxBattler, canCancel = false, mode = 0, &block)
        AnilAIBridge.set_battle_phase("party_menu", idxBattler, canCancel)
        anil_ai_orig_pbPartyScreen(idxBattler, canCancel, mode, &block)
      ensure
        AnilAIBridge.set_battle_phase("animating", idxBattler, false)
      end
    end

    unless method_defined?(:anil_ai_orig_pbItemMenu)
      alias anil_ai_orig_pbItemMenu pbItemMenu
      def pbItemMenu(idxBattler, *args, &block)
        AnilAIBridge.set_battle_phase("bag_menu", idxBattler, true)
        anil_ai_orig_pbItemMenu(idxBattler, *args, &block)
      ensure
        AnilAIBridge.set_battle_phase("animating", idxBattler, false)
      end
    end
  end
end
