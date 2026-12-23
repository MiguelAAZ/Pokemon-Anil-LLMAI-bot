#===============================================================================
# Anil AI Bridge - Game State & Map Grid Serializer
#===============================================================================

module AnilAIBridge
  DIR_NAMES = {
    2 => "down",
    4 => "left",
    6 => "right",
    8 => "up"
  }.freeze

  RELEVANT_TERRAINS = [
    :Ledge, :Grass, :TallGrass, :Water, :StillWater, :DeepWater,
    :Waterfall, :Ice, :Sand, :Bridge, :Rock
  ].freeze

  def self.detect_mode
    modal = respond_to?(:current_modal) ? current_modal : nil
    if modal
      case modal[:type]
      when "choice"
        return "choice"
      when "dialogue"
        return "dialogue"
      when "item_popup"
        return "item_popup"
      when "mart_buy", "mart_quantity"
        return "mart"
      when "bag_menu"
        return "battle" if ($game_temp&.in_battle) || ($scene && $scene.class.name.include?("Battle"))
        return "bag"
      when "pause_menu"
        return "pause_menu"
      when "party_menu"
        return "battle" if ($game_temp&.in_battle) || ($scene && $scene.class.name.include?("Battle"))
        return "party_menu"
      when "forget_move"
        return "forget_move"
      when "pokedex_entry", "evolution"
        return "item_popup"
      end
    end
    return "choice" if @active_choices
    return "dialogue" if @active_message
    scene_name = $scene ? $scene.class.name : ""
    return "battle" if ($game_temp&.in_battle) || scene_name.include?("Battle")
    return "title" if scene_name.include?("Title") || scene_name.include?("Load")
    return "overworld" if defined?(Scene_Map) && $scene.is_a?(Scene_Map)
    return "menu" if !scene_name.empty?
    "unknown"
  end

  def self.serialize_party
    return [] unless $player && $player.respond_to?(:party) && $player.party
    $player.party.each_with_index.map do |pkmn, idx|
      next nil if pkmn.nil?
      moves = (pkmn.moves || []).map do |mv|
        next nil if mv.nil?
        {
          "id"       => mv.id.to_s,
          "name"     => (mv.name rescue mv.id.to_s),
          "pp"       => mv.pp.to_i,
          "total_pp" => mv.total_pp.to_i
        }
      end.compact
      {
        "slot"     => idx,
        "name"     => pkmn.name.to_s,
        "species"  => pkmn.species.to_s,
        "level"    => pkmn.level.to_i,
        "hp"       => pkmn.hp.to_i,
        "total_hp" => pkmn.totalhp.to_i,
        "status"   => pkmn.status.to_s,
        "fainted"  => (pkmn.fainted? rescue (pkmn.hp.to_i <= 0)),
        "item"     => (pkmn.item_id.to_s rescue ""),
        "moves"    => moves
      }
    end.compact
  end

  def self.extract_event_summary(ev)
    is_warp = false
    target_map_id = nil
    list = ev.respond_to?(:list) ? ev.list : nil
    if list.is_a?(Array)
      list.each do |cmd|
        if cmd.code == 201
          is_warp = true
          if cmd.parameters && cmd.parameters[0] == 0
            target_map_id = cmd.parameters[1].to_i
          end
          break
        elsif cmd.code == 355 && cmd.parameters && cmd.parameters[0].to_s =~ /transfer|pbFadeOutIn/i
          is_warp = true
        end
      end
    end
    {
      "id"            => ev.id.to_i,
      "name"          => ev.name.to_s,
      "x"             => ev.x.to_i,
      "y"             => ev.y.to_i,
      "direction"     => ev.direction.to_i,
      "trigger"       => (ev.trigger.to_i rescue 0),
      "through"       => (!!ev.through rescue false),
      "is_warp"       => is_warp,
      "target_map_id" => target_map_id,
      "has_graphic"   => ((!ev.character_name.to_s.empty? || ev.tile_id.to_i > 0) rescue true),
      "has_commands"  => (list.is_a?(Array) && list.length > 1)
    }
  end

  def self.serialize_nearby_events(max_dist = 12)
    return [] unless $game_map && $game_player && $game_map.events
    px = $game_player.x.to_i
    py = $game_player.y.to_i
    results = []
    $game_map.events.each_value do |ev|
      next if ev.nil?
      erased = ev.respond_to?(:erased?) ? ev.erased? : ev.instance_variable_get(:@erased)
      next if erased
      dist = (ev.x.to_i - px).abs + (ev.y.to_i - py).abs
      next if dist > max_dist
      results << extract_event_summary(ev)
    end
    results.sort_by { |e| (e["x"] - px).abs + (e["y"] - py).abs }
  end

  def self.serialize_player
    return nil unless $game_player && $game_map
    dir = $game_player.direction.to_i
    lvl_cap = nil
    if defined?(LevelCapsEX) && LevelCapsEX.respond_to?(:level_cap)
      lvl_cap = (LevelCapsEX.level_cap rescue nil)
    end
    {
      "map_id"    => $game_map.map_id.to_i,
      "map_name"  => ($game_map.name.to_s rescue ""),
      "x"         => $game_player.x.to_i,
      "y"         => $game_player.y.to_i,
      "direction" => dir,
      "dir_name"  => DIR_NAMES[dir] || "down",
      "moving"    => (!!$game_player.moving? rescue false),
      "money"     => ($player ? $player.money.to_i : 0),
      "badges"    => ($player && $player.respond_to?(:badge_count) ? $player.badge_count.to_i : 0),
      "level_cap" => lvl_cap,
      "in_event"  => (!!($game_system&.map_interpreter&.running?) rescue false)
    }
  end

  def self.serialize_bag_summary(max_items = 40)
    return [] unless $bag && $bag.respond_to?(:pockets)
    items = []
    # Prioritize Poké Balls (3), medicine (2), items (1), key items (8), then remaining pockets
    pockets = $bag.pockets
    return [] unless pockets.is_a?(Array)
    priority_order = [3, 2, 1, 8, 5, 7, 4, 6]
    seen_pockets = {}
    ordered_pockets = []
    priority_order.each do |p|
      next if p <= 0 || p >= pockets.length || seen_pockets[p]
      seen_pockets[p] = true
      ordered_pockets << p
    end
    (1...pockets.length).each do |p|
      next if seen_pockets[p]
      ordered_pockets << p
    end
    ordered_pockets.each do |pocket_idx|
      pocket = pockets[pocket_idx]
      next unless pocket.is_a?(Array)
      pocket.each do |entry|
        next unless entry.is_a?(Array) && entry.length >= 2
        item_id = entry[0]
        qty = entry[1].to_i
        next if qty <= 0
        item_data = (GameData::Item.try_get(item_id) rescue nil)
        items << {
          "id"       => item_id.to_s,
          "name"     => (item_data ? item_data.name.to_s : item_id.to_s),
          "pocket"   => pocket_idx,
          "quantity" => qty
        }
        return items if items.length >= max_items
      end
    end
    items
  rescue Exception
    []
  end

  def self.serialize_state
    mode = detect_mode
    scene_name = $scene ? $scene.class.name : nil
    battle_info = respond_to?(:serialize_battle) ? serialize_battle : nil
    modal = respond_to?(:current_modal) ? current_modal : nil
    dlg_text = @active_message
    dlg_choices = @active_choices
    if modal
      dlg_text ||= modal[:text]
      dlg_choices ||= modal[:choices]
    end
    mart_info = respond_to?(:serialize_mart) ? serialize_mart : nil
    bag_menu_info = respond_to?(:serialize_bag_menu) ? serialize_bag_menu : nil
    pause_menu_info = respond_to?(:serialize_pause_menu) ? serialize_pause_menu : nil
    party_menu_info = respond_to?(:serialize_party_menu) ? serialize_party_menu : nil
    forget_move_info = respond_to?(:serialize_forget_move) ? serialize_forget_move : nil
    {
      "bridge_version" => VERSION,
      "frame"          => (Graphics.respond_to?(:frame_count) ? Graphics.frame_count.to_i : 0),
      "scene"          => scene_name,
      "mode"           => mode,
      "player"         => serialize_player,
      "party"          => serialize_party,
      "bag"            => serialize_bag_summary,
      "dialogue"       => {
        "active"  => (!dlg_text.nil? || !dlg_choices.nil?),
        "text"    => dlg_text,
        "choices" => dlg_choices,
        "recent"  => @recent_messages.last(5)
      },
      "nearby_events"  => serialize_nearby_events(12),
      "battle"         => battle_info,
      "mart"           => mart_info,
      "bag_menu"       => bag_menu_info,
      "pause_menu"     => pause_menu_info,
      "party_menu"     => party_menu_info,
      "forget_move"    => forget_move_info
    }
  end

  def self.serialize_map_grid(radius = 15)
    return nil unless $game_map && $game_player
    r = radius.to_i
    r = 1 if r < 1
    r = 25 if r > 25

    px = $game_player.x.to_i
    py = $game_player.y.to_i
    map_w = $game_map.width.to_i
    map_h = $game_map.height.to_i
    return nil if map_w <= 0 || map_h <= 0

    min_x = [0, px - r].max
    max_x = [map_w - 1, px + r].min
    min_y = [0, py - r].max
    max_y = [map_h - 1, py + r].min

    rows = []
    terrains = []
    (min_y..max_y).each do |ty|
      row_masks = []
      row_terrains = []
      (min_x..max_x).each do |tx|
        mask = 0
        mask |= 1 if ($game_player.passable?(tx, ty, 8) rescue false) # UP
        mask |= 2 if ($game_player.passable?(tx, ty, 2) rescue false) # DOWN
        mask |= 4 if ($game_player.passable?(tx, ty, 4) rescue false) # LEFT
        mask |= 8 if ($game_player.passable?(tx, ty, 6) rescue false) # RIGHT
        row_masks << mask

        t_id = ($game_map.terrain_tag(tx, ty).id rescue nil)
        row_terrains << (RELEVANT_TERRAINS.include?(t_id) ? t_id.to_s : nil)
      end
      rows << row_masks
      terrains << row_terrains
    end

    events = []
    if $game_map.events
      $game_map.events.each_value do |ev|
        next if ev.nil?
        erased = ev.respond_to?(:erased?) ? ev.erased? : ev.instance_variable_get(:@erased)
        next if erased
        ex = ev.x.to_i
        ey = ev.y.to_i
        next if ex < min_x || ex > max_x || ey < min_y || ey > max_y
        events << extract_event_summary(ev)
      end
    end

    {
      "map_id"   => $game_map.map_id.to_i,
      "map_name" => ($game_map.name.to_s rescue ""),
      "width"    => map_w,
      "height"   => map_h,
      "origin_x" => min_x,
      "origin_y" => min_y,
      "grid_w"   => (max_x - min_x + 1),
      "grid_h"   => (max_y - min_y + 1),
      "player_x" => px,
      "player_y" => py,
      "passable" => rows,
      "terrain"  => terrains,
      "events"   => events
    }
  end
end
