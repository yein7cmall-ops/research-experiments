`timescale 1ns/1ps
`default_nettype none
// BLAB3 keeps raw query (op 3) and counterexamples (op 5) intact. Op 6 runs both
// internally. Conditional output only under a deterministic SINGLE-feature model.
// Zero-based bytes: 0=A3, 1=reason, 2=axis bitset, 3=conditional level bitset,
// 4=raw code, 5=raw level bitset, 6=projected latency, 7=raw latency,
// 8..11=conditional supports, 12..13=raw masks, 14=counterexamples, 15=cross-source.
module join_rules(input wire clk,rst,start,input wire [7:0] op,input wire [87:0] packet,
                  output wire done,output wire [127:0] result);
 localparam IDLE=0,WAIT_BOTH=1,DECIDE=2,PROJECT=3,WAIT_RULE=4,EMIT=5;
 reg [2:0] phase;
 reg rvalid,cvalid,finished;
 reg [127:0] answer,raw;
 reg [87:0] question;
 reg [7:0] reason;
 wire [127:0] norm,scan;
 wire rdone,cdone;
 wire joined=(op==6);
 wire [87:0] context_free={24'b0,packet[63:48],32'b0,packet[15:0]};
 wire [2:0] comparable={scan[12],scan[10],scan[9]};
 wire [2:0] refuted={scan[20],scan[18],scan[17]};
 wire [2:0] separate={scan[28],scan[26],scan[25]};
 wire [2:0] available=comparable&~refuted;
 wire one=available==1||available==2||available==4;
 wire [3:0] raw_term={available,1'b0};
 wire [87:0] projected={24'b0,question[63:48],
   (available[2]?question[47:40]:8'd0),(available[1]?question[39:32]:8'd0),
   (available[0]?question[31:24]:8'd0),8'b0,question[15:0]};
 wire send_original=start&&phase==IDLE;
 wire projecting=phase==PROJECT;
 counter structural(.clk(clk),.rst(rst),.start(send_original),.cmd(joined?8'd5:op),.packet(joined?context_free:packet),.done(cdone),.result(scan));
 relation core(.clk(clk),.rst(rst),.start((send_original&&op!=5)||projecting),.cmd(joined?8'd3:op),.packet(projecting?projected:packet),.done(rdone),.result(norm));
 assign result=joined?answer:(op==5?scan:norm);
 assign done=joined?finished:(op==5?cdone:rdone);
 wire issue=reason==1;
 wire [7:0] level=issue?norm[15:8]:8'b0;
 wire [31:0] cited=issue?norm[79:48]:32'b0;
 wire [7:0] latency=issue?norm[31:24]:8'd241;
 always @(posedge clk)begin
  finished<=0;
  if(rst)begin phase<=IDLE;rvalid<=0;cvalid<=0;answer<=0;reason<=0;raw<=0;question<=0;end
  else case(phase)
   IDLE:if(start&&joined)begin
    rvalid<=0;cvalid<=0;question<=packet;phase<=WAIT_BOTH;reason<=0;
   end
   WAIT_BOTH:begin
    if(rdone)begin rvalid<=1;raw<=norm;end
    if(cdone)cvalid<=1;
    if(rvalid&&cvalid)phase<=DECIDE;
   end
   DECIDE:begin
    phase<=EMIT;
    if(raw[7:0]==255||scan[7:0]!=8'hc2||scan[117:112]!=raw[117:112]||!question[23:16])reason<=7;
    else if(raw[7:0]==1||(raw[7:0]==3&&raw[111:80]==0))reason<=2;
    else if(comparable!=7)reason<=3;
    else if(!one)reason<=4;
    else if(separate!=refuted)reason<=5;
    else if(!raw[32+raw_term])reason<=6;
    else phase<=PROJECT;
   end
   PROJECT:phase<=WAIT_RULE;
   WAIT_RULE:if(rdone)begin
    reason<=((norm[7:0]==2)&&(norm[19:16]==raw_term)&&norm[32+raw_term]&&((raw[15:8]&norm[15:8])==norm[15:8]))?1:6;
    phase<=EMIT;
   end
   EMIT:begin
    answer<={scan[31:16],raw[47:32],cited,raw[31:24],latency,raw[15:0],level,5'b0,available,reason,8'ha3};
    finished<=1;phase<=IDLE;
   end
   default:phase<=IDLE;
  endcase
 end
endmodule
`default_nettype wire
