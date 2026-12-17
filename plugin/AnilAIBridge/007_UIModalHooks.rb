#===============================================================================
# Anil AI Bridge - UI Modal Hooks (ItemFind, GetKeyItem, PokeMart)
#===============================================================================

module AnilAIBridge
  @modal_stack = []

  def self.push_modal(entry)
    @modal_stack << entry
  end

  def self.pop_modal
    @modal_stack.pop
  end

  def self.current_modal
    @modal_stack.last
  end

  def self.serialize_mart
    modal = current_modal
    return nil unless modal
    type = modal[:type]
    return nil unless type == "mart_buy" || type == "mart_quantity"

    if type == "mart_quantity"
      return {
        "phase"        => "quantity",
        "cursor_index" => 0,
        "money"        => ($player ? $player.money.to_i : 0),
        "stock"        => [],
        "text"         => modal[:text],
        "item"         => modal[:item],
        "max_quantity" => modal[:max]
      }
    end

    scene = modal[:scene]
    cursor = 0
    stock_list = []
    if scene
      sprites = (scene.instance_variable_get(:@sprites) rescue nil)
      if sprites && sprites["itemwindow"]
        cursor = (sprites["itemwindow"].index.to_i rescue 0)
      end
      raw_stock = (scene.instance_variable_get(:@stock) rescue nil)
      adapter = (scene.instance_variable_get(:@adapter) rescue nil)
      if raw_stock.is_a?(Array)
        raw_stock.each_with_index do |itm, idx|
          item_obj = (GameData::Item.try_get(itm) rescue nil)
          name = if adapter && adapter.respond_to?(:getName)
                   (adapter.getName(itm).to_s rescue itm.to_s)
                 elsif item_obj
                   item_obj.name.to_s
                 else
                   itm.to_s
                 end
          price = if adapter && adapter.respond_to?(:getPrice)
                    (adapter.getPrice(itm).to_i rescue 0)
                  elsif item_obj
                    item_obj.price.to_i
                  else
                    0
                  end
          stock_list << {
            "index" => idx,
            "id"    => itm.to_s,
            "name"  => name,
            "price" => price
          }
        end
      end
    end

    {
      "phase"        => "buy_list",
      "cursor_index" => cursor,
      "money"        => ($player ? $player.money.to_i : 0),
      "stock"        => stock_list,
      "text"         => nil,
      "item"         => nil,
      "max_quantity" => nil
    }
  rescue Exception => e
    log("serialize_mart error: #{e.class}: #{e.message}")
    nil
  end
end

if defined?(PokemonItemFind_Scene)
  class PokemonItemFind_Scene
    unless method_defined?(:anil_ai_orig_pbShow)
      alias anil_ai_orig_pbShow pbShow
      def pbShow(item)
        item_obj = (GameData::Item.try_get(item) rescue nil)
        name = item_obj ? item_obj.name.to_s : item.to_s
        desc = item_obj ? AnilAIBridge.strip_text_tags(item_obj.description.to_s) : ""
        text = desc.empty? ? name : "#{name}: #{desc}"
        AnilAIBridge.push_modal({ type: "item_popup", text: text })
        anil_ai_orig_pbShow(item)
      ensure
        AnilAIBridge.pop_modal
      end
    end
  end
end

if defined?(GetKeyItemScene)
  class GetKeyItemScene
    unless method_defined?(:anil_ai_orig_pbStartScene)
      alias anil_ai_orig_pbStartScene pbStartScene
      def pbStartScene
        item_obj = (GameData::Item.try_get(@item) rescue nil)
        name = item_obj ? item_obj.name.to_s : @item.to_s
        AnilAIBridge.push_modal({ type: "item_popup", text: "Objeto clave recibido: #{name}" })
        anil_ai_orig_pbStartScene
      end
    end

    unless method_defined?(:anil_ai_orig_pbEndScene)
      alias anil_ai_orig_pbEndScene pbEndScene
      def pbEndScene
        anil_ai_orig_pbEndScene
      ensure
        AnilAIBridge.pop_modal if AnilAIBridge.current_modal && AnilAIBridge.current_modal[:type] == "item_popup"
      end
    end
  end
end

if defined?(PokemonMart_Scene)
  class PokemonMart_Scene
    unless method_defined?(:anil_ai_orig_pbChooseBuyItem)
      alias anil_ai_orig_pbChooseBuyItem pbChooseBuyItem
      def pbChooseBuyItem
        AnilAIBridge.push_modal({ type: "mart_buy", scene: self })
        anil_ai_orig_pbChooseBuyItem
      ensure
        AnilAIBridge.pop_modal
      end
    end

    unless method_defined?(:anil_ai_orig_pbChooseNumber)
      alias anil_ai_orig_pbChooseNumber pbChooseNumber
      def pbChooseNumber(helptext, item, maximum)
        AnilAIBridge.push_modal({
          type: "mart_quantity",
          text: AnilAIBridge.strip_text_tags(helptext),
          item: item.to_s,
          max:  maximum.to_i
        })
        anil_ai_orig_pbChooseNumber(helptext, item, maximum)
      ensure
        AnilAIBridge.pop_modal
      end
    end

    unless method_defined?(:anil_ai_orig_pbConfirm)
      alias anil_ai_orig_pbConfirm pbConfirm
      def pbConfirm(msg)
        AnilAIBridge.push_modal({
          type:    "choice",
          text:    AnilAIBridge.strip_text_tags(msg),
          choices: {
            "commands" => ["Sí", "No"],
            "default"  => 0,
            "cancel"   => 2
          }
        })
        anil_ai_orig_pbConfirm(msg)
      ensure
        AnilAIBridge.pop_modal
      end
    end

    unless method_defined?(:anil_ai_orig_pbDisplayPaused)
      alias anil_ai_orig_pbDisplayPaused pbDisplayPaused
      def pbDisplayPaused(msg, &block)
        AnilAIBridge.push_modal({
          type: "dialogue",
          text: AnilAIBridge.strip_text_tags(msg)
        })
        anil_ai_orig_pbDisplayPaused(msg, &block)
      ensure
        AnilAIBridge.pop_modal
      end
    end
  end
end
